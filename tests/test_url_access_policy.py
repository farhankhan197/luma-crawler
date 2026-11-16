"""Acceptance test for REQ-002-12: every route declares its access policy."""

from django.urls import URLPattern, URLResolver, get_resolver


def _leaf_patterns(patterns, prefix=""):
    for pattern in patterns:
        route = f"{prefix}{pattern.pattern}"
        if isinstance(pattern, URLResolver):
            yield from _leaf_patterns(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route, pattern.callback, pattern


def test_every_url_callback_declares_public_or_protected_policy():
    """Walk the full URL tree, including included URLconfs and admin."""
    undeclared = []
    for route, callback, pattern in _leaf_patterns(get_resolver().url_patterns):
        policy = getattr(callback, "_access_policy", getattr(pattern, "_access_policy", None))
        has_permission_check = bool(
            getattr(callback, "_requires_permission_check", False)
            or getattr(callback, "_access_policy_check", False)
            or getattr(pattern, "_requires_permission_check", False)
        )
        if policy == "public":
            continue
        if policy == "protected" and has_permission_check:
            continue
        undeclared.append((route, callback.__module__, callback.__qualname__, policy))

    assert not undeclared, (
        "Every URL callback must have an explicit @public_view marker or a "
        "protected permission check: "
        f"{undeclared}"
    )
