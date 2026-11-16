from django.contrib.auth import user_logged_in, user_logged_out, user_login_failed
from django.contrib.auth.models import Group, User
from django.db.models.signals import post_migrate
from django.dispatch import receiver

from accounts.models import AuditLog


@receiver(post_migrate)
def ensure_platform_groups(sender, **kwargs):
    if sender.name != "accounts":
        return
    Group.objects.get_or_create(name="Admin")
    Group.objects.get_or_create(name="Scraper Operator")


def _ip(request):
    return request.META.get("REMOTE_ADDR") if request else None


@receiver(user_logged_in)
def audit_sign_in(sender, request, user, **kwargs):
    AuditLog.objects.create(actor=user, action="signin.succeeded", ip_address=_ip(request))


@receiver(user_login_failed)
def audit_failed_sign_in(sender, credentials, request, **kwargs):
    username = str(credentials.get("username", ""))[:150]
    user = User.objects.filter(username__iexact=username).first() if username else None
    AuditLog.objects.create(actor=user, action="signin.failed", ip_address=_ip(request), metadata={"username": username})


@receiver(user_logged_out)
def audit_sign_out(sender, request, user, **kwargs):
    AuditLog.objects.create(actor=user, action="signin.ended", ip_address=_ip(request))
