"""
lumacrawl/rendering.py
----------------------
Spec 005 draft rendering: caption, alt text and a 1080x1350 JPEG drawn from a
page's image template.

The renderer only ever draws the platform's own graphic. It never fetches or
embeds a host cover image; Spec 009 can add that behind
``Host.cover_image_permission``.
"""
from __future__ import annotations

import base64
import glob
import html
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

MAX_CAPTION = 2200
IMAGE_WIDTH = 1080
IMAGE_HEIGHT = 1350
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ASSET_FONTS = Path(settings.BASE_DIR) / "assets" / "fonts"
HANDLE_PATTERN = re.compile(r"(?<!\w)@[A-Za-z0-9_.]{2,}", re.UNICODE)
TOKEN_PATTERN = re.compile(r"\{([a-z_]+)\}", re.IGNORECASE)


def _page_zone(page):
    try:
        return ZoneInfo(page.timezone or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def event_facts_for_text(event, page):
    zone = _page_zone(page)
    start = timezone.localtime(event.start_at, zone) if event.start_at else None
    date_text = start.strftime("%a %d %b %Y") if start else "Date to be announced"
    time_text = start.strftime("%I:%M %p").lstrip("0") if start else "Time to be announced"
    city = (event.city or "").strip()
    venue = (event.venue_name or "").strip()
    host = ""
    first_host = event.event_hosts.select_related("host").first()
    if first_host and first_host.host.name:
        host = first_host.host.name.strip()
    elif event.calendar and event.calendar.name:
        host = event.calendar.name.strip()
    if not host:
        host = "the host"
    if event.url:
        link = event.url.strip()
        if link.startswith(("http://", "https://")):
            pass
        elif event.slug:
            link = f"https://lu.ma/{event.slug.strip()}"
        else:
            link = f"https://lu.ma/{link}"
    elif event.slug:
        link = f"https://lu.ma/{event.slug.strip()}"
    else:
        link = "https://lu.ma"
    venue_line = f", {venue}" if venue and venue.lower() != city.lower() else ""
    return {
        "title": (event.name or "Untitled event").strip(),
        "date": date_text,
        "time": time_text,
        "city": city or "India",
        "venue": venue,
        "venue_line": venue_line,
        "host": host,
        "link": link,
    }


def _tokens(definition, values):
    def replace(match):
        key = match.group(1).lower()
        return str(values.get(key, ""))

    return TOKEN_PATTERN.sub(replace, definition or "")


def _strip_handles(text):
    text = HANDLE_PATTERN.sub("", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def _hashtags(values):
    tags = [str(tag).strip() for tag in values or [] if str(tag).strip()]
    tags = [tag if tag.startswith("#") else f"#{tag}" for tag in tags]
    return " ".join(dict.fromkeys(tags))


def _credit_and_link(values):
    return f"Hosted by {values['host']}\n\nEvent details and updates: {values['link']}"


def render_caption(event, page, template, category=None):
    """Return a caption within 2,200 characters, with credit and Luma pointer."""
    values = event_facts_for_text(event, page)
    definition = template.definition or {}
    tags = definition.get("hashtags") or (category.hashtags if category else [])
    values["hashtags"] = _hashtags(tags)
    body = definition.get("body") or (
        "{title}\n\n{date} · {time}\n{city}{venue_line}\n\n"
        "Hosted by {host}\n\nEvent details and updates: {link}\n\n{hashtags}"
    )
    caption = _tokens(body, values)
    credit = _credit_and_link(values)
    if "Hosted by" not in caption:
        caption = f"{caption}\n\n{credit}"
    if values["link"] not in caption and "link in bio" not in caption.lower():
        caption = f"{caption}\n\n{credit}"
    if values["hashtags"] and values["hashtags"] not in caption:
        caption = f"{caption}\n\n{values['hashtags']}"
    caption = _strip_handles(caption).strip()

    if len(caption) > MAX_CAPTION:
        tail_parts = [credit]
        if values["hashtags"]:
            tail_parts.append(values["hashtags"])
        tail = "\n\n".join(tail_parts)
        # Keep the credit and pointer verbatim, trim the body to fit.
        room = MAX_CAPTION - len(tail) - 4
        head = caption[: max(0, room)].rstrip()
        caption = f"{head}\n\n{tail}" if head else tail
    if len(caption) > MAX_CAPTION:
        caption = caption[:MAX_CAPTION]
    return caption


def render_alt_text(event, page, template, category=None):
    values = event_facts_for_text(event, page)
    definition = template.definition or {}
    alt = definition.get("alt") or (
        "Poster for {title}. {date} at {time}, {city}. Hosted by {host}. "
        "Full details on Luma."
    )
    category_name = category.name if category else "event"
    values["category"] = category_name
    return _strip_handles(_tokens(alt, values)).strip()


def _font_css():
    faces = []
    for filename, family, weight in (
        ("NotoSans-Regular.ttf", "NotoSans", 400),
        ("NotoSans-Bold.ttf", "NotoSans", 700),
        ("NotoSansDevanagari-Regular.ttf", "NotoSansDevanagari", 400),
    ):
        path = ASSET_FONTS / filename
        if not path.exists():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        faces.append(
            "@font-face{font-family:'%s';font-style:normal;font-weight:%s;"
            "src:url(data:font/ttf;base64,%s) format('truetype');}"
            % (family, weight, encoded)
        )
    return "".join(faces)


def chromium_executable():
    """Return an explicit Chromium path when Playwright's shell is missing."""
    override = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if override and Path(override).exists():
        return override
    patterns = [
        str(Path.home() / "AppData/Local/ms-playwright/chromium-*/chrome-win64/chrome.exe"),
        str(Path.home() / ".cache/ms-playwright/chromium-*/chrome-linux/chrome"),
    ]
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[-1]
    return None


def build_image_html(event, page, template, category=None):
    values = event_facts_for_text(event, page)
    definition = template.definition or {}
    safe_values = {key: html.escape(str(value)) for key, value in values.items()}
    safe_values["category"] = html.escape(category.name if category else "Events")
    safe_values["eyebrow"] = html.escape(definition.get("eyebrow", "EVENTS"))
    safe_values["accent"] = definition.get("accent", "#38bdf8")
    safe_values["background"] = definition.get("background", "#0b1220")
    body = _tokens(definition.get("html") or "<div class='poster'>{title}</div>", safe_values)
    css = _tokens(definition.get("css") or "", safe_values)
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"{_font_css()}{css}</style></head><body>{body}</body></html>"
    )


def render_image(event, page, template, category, output_path):
    """Render the template to a JPEG and return the path."""
    from playwright.sync_api import sync_playwright

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    markup = build_image_html(event, page, template, category)
    kwargs = {}
    executable = chromium_executable()
    if executable:
        kwargs["executable_path"] = executable
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**kwargs, args=["--disable-dev-shm-usage"])
        try:
            page_obj = browser.new_page(
                viewport={"width": IMAGE_WIDTH, "height": IMAGE_HEIGHT},
                device_scale_factor=1,
            )
            page_obj.set_content(markup, wait_until="load")
            page_obj.screenshot(path=str(output_path), type="jpeg", quality=92, full_page=False)
        finally:
            browser.close()
    if output_path.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError(f"Rendered image is over 8 MB: {output_path.stat().st_size} bytes")
    return output_path


def render_draft_assets(event, page, image_template, caption_template, category=None):
    """Build all draft fields and write the image under MEDIA_ROOT."""
    caption = render_caption(event, page, caption_template, category)
    alt_text = render_alt_text(event, page, caption_template, category)
    relative = Path("drafts") / str(event.pk) / f"page-{page.pk}.jpg"
    absolute = Path(settings.MEDIA_ROOT) / relative
    render_image(event, page, image_template, category, absolute)
    return {
        "caption": caption,
        "alt_text": alt_text,
        "image_path": absolute,
        "image_url": f"{settings.MEDIA_URL}{relative.as_posix()}",
    }
