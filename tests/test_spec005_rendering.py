"""Spec 005 rendering (REQ-005-07, 08, 09; AC-005-05/06/07)."""

import pytest
from PIL import Image
from django.utils import timezone

from accounts.models import InstagramPage
from lumacrawl.models import Category, Event, Template
from lumacrawl import rendering

pytestmark = pytest.mark.django_db


def make_page_and_category():
    page = InstagramPage.objects.create(
        name="Tech Events", slug="tech-events", status=InstagramPage.STATUS_PRACTICE,
        geography=["IN"], lead_min_days=0, lead_max_days=365, timezone="Asia/Kolkata",
    )
    category = Category.objects.create(slug="tech", name="Tech", hashtags=["#TechEvents"])
    image = Template.objects.create(
        page=page, kind=Template.KIND_IMAGE,
        definition={
            "accent": "#38bdf8", "background": "#0b1220", "eyebrow": "INDIA TECH EVENTS",
            "html": (
                "<div class='poster'><p class='eyebrow'>{eyebrow}</p>"
                "<h1 class='title'>{title}</h1><p class='meta'>{date} · {time}</p>"
                "<p class='meta'>{city}{venue}</p><p class='credit'>Hosted by {host}</p>"
                "<p class='link'>Full details on Luma · luma.com</p></div>"
            ),
            "css": (
                "*{box-sizing:border-box}html,body{margin:0;width:1080px;height:1350px;}"
                ".poster{position:relative;width:1080px;height:1350px;padding:90px;color:#f8fafc;"
                "background:{background};font-family:'NotoSans','NotoSansDevanagari',sans-serif;}"
                ".title{font-size:80px;line-height:1.1;}"
            ),
        },
    )
    caption = Template.objects.create(
        page=page, kind=Template.KIND_CAPTION,
        definition={
            "body": "{title}\n\n{date} · {time}\n{city}{venue_line}\n\nHosted by {host}\n\n{link}\n\n{hashtags}",
            "hashtags": ["#TechEvents", "#IndiaTech"],
            "alt": "Poster for {title}. {date} at {time}, {city}. Hosted by {host}.",
        },
    )
    return page, category, image, caption


def make_event(**kwargs):
    defaults = dict(
        luma_id="evt-render", name="AI Meetup", url="https://lu.ma/evt-render",
        description="Robot demos", city="Bengaluru", venue_name="WeWork",
        country="IN", start_at=timezone.now(),
        cover_url="https://images.example.com/host-cover.jpg",
    )
    defaults.update(kwargs)
    return Event.objects.create(**defaults)


def test_caption_keeps_credit_link_and_no_handle_when_long():
    page, category, _, caption_template = make_page_and_category()
    event = make_event(name="A" * 950 + " @somehandle", description="B" * 2000)
    caption = rendering.render_caption(event, page, caption_template, category)
    assert len(caption) <= rendering.MAX_CAPTION
    assert "Hosted by" in caption
    assert "https://lu.ma/evt-render" in caption
    assert "@somehandle" not in caption
    assert "#TechEvents" in caption


def test_caption_escapes_handles_from_template_values():
    page, category, _, caption_template = make_page_and_category()
    event = make_event(name="Meet @nothandle")
    caption = rendering.render_caption(event, page, caption_template, category)
    assert "@nothandle" not in caption


def test_caption_normalises_a_bare_slug_into_a_luma_link():
    page, category, _, caption_template = make_page_and_category()
    event = make_event(url="2o05q51x")
    caption = rendering.render_caption(event, page, caption_template, category)
    assert "https://lu.ma/2o05q51x" in caption


def test_alt_text_uses_event_facts():
    page, category, _, caption_template = make_page_and_category()
    event = make_event()
    alt = rendering.render_alt_text(event, page, caption_template, category)
    assert "AI Meetup" in alt
    assert "Bengaluru" in alt
    assert "@" not in alt


def test_image_html_never_includes_host_cover():
    page, category, image_template, _ = make_page_and_category()
    event = make_event()
    markup = rendering.build_image_html(event, page, image_template, category)
    assert "host-cover.jpg" not in markup
    assert "images.example.com" not in markup
    assert "<h1 class='title'>AI Meetup</h1>" in markup


def test_fonts_are_bundled():
    for name in ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSansDevanagari-Regular.ttf", "OFL.txt"):
        assert (rendering.ASSET_FONTS / name).exists(), name


def test_renders_hindi_and_english_jpeg(tmp_path):
    if rendering.chromium_executable() is None:
        pytest.skip("No Chromium build available")
    page, category, image_template, _ = make_page_and_category()
    event = make_event(name="AI और रोबोटिक्स Meetup")
    output = tmp_path / "sample.jpg"
    rendering.render_image(event, page, image_template, category, output)
    with Image.open(output) as image:
        assert image.format == "JPEG"
        assert image.size == (rendering.IMAGE_WIDTH, rendering.IMAGE_HEIGHT)
    assert output.stat().st_size < rendering.MAX_IMAGE_BYTES
