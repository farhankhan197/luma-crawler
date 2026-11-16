from datetime import datetime, timedelta, timezone as datetime_timezone

from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils import timezone


class IdleSessionTimeoutMiddleware:
    """Expire authenticated sessions after configured inactivity."""

    marker = "_account_last_activity"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = timezone.now()
            last = request.session.get(self.marker)
            if last and (now - datetime.fromtimestamp(last, tz=datetime_timezone.utc)) > timedelta(seconds=settings.ACCOUNT_IDLE_TIMEOUT_SECONDS):
                logout(request)
                request.session.flush()
                return redirect("accounts:login")
            request.session[self.marker] = now.timestamp()
        return self.get_response(request)


class RequiredTwoFactorMiddleware:
    """Keep Admin and Page Manager accounts in enrollment until confirmed."""

    allowed_prefixes = ("/accounts/2fa/setup/", "/accounts/logout/", "/static/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not request.path.startswith(self.allowed_prefixes):
            required = user.groups.filter(name="Admin").exists() or user.page_memberships.filter(role="Page Manager").exists()
            if required:
                profile = getattr(user, "security_profile", None)
                if not profile or not profile.totp_confirmed:
                    from django.shortcuts import redirect

                    return redirect("accounts:totp_setup")
        return self.get_response(request)
