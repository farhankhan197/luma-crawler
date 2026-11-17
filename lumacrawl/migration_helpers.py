"""Pure helpers shared by forward data migrations and their tests."""

from urllib.parse import urlparse


def classify_legacy_host_target(*, luma_id, url, host_kinds):
    """Return the replacement kind, or None when evidence is ambiguous.

    A known Host record wins over the URL route. This preserves the target's
    semantic kind when old data uses a noncanonical route. Otherwise, only the
    explicitly supported profile and calendar route prefixes are accepted.
    """
    host_kind = host_kinds.get(luma_id) if luma_id else None
    if host_kind == "user":
        return "host_profile"
    if host_kind == "calendar":
        return "host_calendar"

    path = urlparse(url or "").path.lower().strip("/")
    if path.startswith("user/"):
        return "host_profile"
    if path.startswith("calendar/"):
        return "host_calendar"
    return None
