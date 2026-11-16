"""Normalize public social handles and links from Luma profile payloads."""
from __future__ import annotations


_BASE_URLS = {
    "instagram": "https://instagram.com/",
    "linkedin": "https://linkedin.com/in/",
    "twitter": "https://x.com/",
    "x": "https://x.com/",
    "tiktok": "https://www.tiktok.com/@",
    "youtube": "https://youtube.com/@",
    "facebook": "https://facebook.com/",
    "github": "https://github.com/",
    "threads": "https://www.threads.net/@",
    "bluesky": "https://bsky.app/profile/",
    "twitch": "https://twitch.tv/",
    "telegram": "https://t.me/",
    "substack": "https://substack.com/@",
}

_HANDLE_FIELDS = {
    "instagram": ("instagram_handle", "instagram"),
    "linkedin": ("linkedin_handle", "linkedin"),
    "twitter": ("twitter_handle", "twitter"),
    "tiktok": ("tiktok_handle", "tiktok"),
    "youtube": ("youtube_handle", "youtube"),
    "facebook": ("facebook_handle", "facebook"),
    "github": ("github_handle", "github"),
    "threads": ("threads_handle", "threads"),
    "bluesky": ("bluesky_handle", "bluesky"),
    "twitch": ("twitch_handle", "twitch"),
    "telegram": ("telegram_handle", "telegram"),
    "substack": ("substack_handle", "substack"),
}


def extract_social_links(profile: dict) -> dict:
    """Return known profile socials plus any explicit links Luma provides."""
    links = {}

    for platform, fields in _HANDLE_FIELDS.items():
        value = next((profile.get(key) for key in fields if profile.get(key)), None)
        if value:
            links[platform] = _normalize(platform, value)

    explicit = (profile.get("social_links") or profile.get("socials") or
                profile.get("social_media_links") or [])
    if isinstance(explicit, dict):
        for platform, value in explicit.items():
            if value:
                key = str(platform).strip().lower()
                if isinstance(value, dict):
                    value = value.get("url") or value.get("link") or value.get("handle")
                if not value:
                    continue
                links[key] = _normalize(key, value)
    elif isinstance(explicit, list):
        for entry in explicit:
            if not isinstance(entry, dict):
                continue
            platform = (entry.get("type") or entry.get("platform") or
                        entry.get("name") or "other")
            value = entry.get("url") or entry.get("link") or entry.get("handle")
            if value:
                key = str(platform).strip().lower()
                links[key] = _normalize(key, value)

    for field in ("website", "website_url"):
        value = profile.get(field)
        if value:
            links.setdefault("website", str(value).strip())
            break

    return links


def _normalize(platform: str, value) -> str:
    text = str(value).strip()
    if not text:
        return ""
    if text.startswith(("https://", "http://")):
        return text
    if platform == "linkedin" and text.startswith("/"):
        return f"https://linkedin.com{text}"
    base = _BASE_URLS.get(platform)
    if not base:
        return text
    return f"{base}{text.lstrip('@')}"
