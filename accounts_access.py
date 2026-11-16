"""Explicit access policy markers for Django view callbacks."""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import URLPattern, URLResolver


def _mark_view(view, policy, *, permission_check=False):
    view._access_policy = policy
    view._requires_permission_check = permission_check
    return view


def public_view(view):
    """Mark a route intentionally accessible without authentication."""
    return _mark_view(view, "public")


def protected_view(view=None, *, permission=None):
    """Mark and enforce authentication plus an optional authorization check."""
    def decorate(callback):
        @wraps(callback)
        def checked(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:login")
            if permission is not None and not permission(request.user, request, *args, **kwargs):
                raise PermissionDenied
            return callback(request, *args, **kwargs)

        return _mark_view(checked, "protected", permission_check=True)

    if view is None:
        return decorate
    return decorate(view)


def mark_admin_url_policies(patterns):
    """Label built-in admin callbacks, whose permissions are enforced by AdminSite."""
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            mark_admin_url_policies(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            # AdminSite wraps each route in its permission gate when it builds
            # this URL list. Put explicit policy metadata on the route object;
            # callable admin methods can be bound methods and cannot always be
            # annotated directly.
            if pattern.name == "login":
                pattern._access_policy = "public"
                pattern._requires_permission_check = False
            else:
                pattern._access_policy = "protected"
                pattern._requires_permission_check = True
