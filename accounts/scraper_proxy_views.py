"""Admin-only proxy controls and review page."""

from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from lumacrawl.models import Proxy


def _admin(user, request, *args, **kwargs):
    return can(user, "manage_proxies")


@protected_view(permission=_admin)
@require_http_methods(["GET", "POST"])
def proxies(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "toggle":
            enabled = request.POST.get("enabled") != "true"
            from django.core.cache import cache
            if enabled and not Proxy.objects.filter(
                active=True, protocol__in=["http", "https"], anonymity__in=["elite", "anonymous"]
            ).exists():
                messages.error(request, "Import at least one eligible proxy before enabling proxy use.")
                return redirect("accounts:proxies")
            cache.set("crawler:use_proxies", enabled, timeout=None)
            audit("crawler.proxies_toggled", actor=request.user, metadata={"enabled": enabled})
            messages.success(request, f"Proxy use {'enabled' if enabled else 'disabled'} for new crawls.")
        elif action == "activate":
            proxy = Proxy.objects.filter(pk=request.POST.get("proxy_id")).first()
            if proxy:
                proxy.active = True
                proxy.consecutive_failures = 0
                proxy.save(update_fields=["active", "consecutive_failures"])
                audit("crawler.proxy_activated", actor=request.user, target=proxy)
        elif action == "deactivate":
            proxy = Proxy.objects.filter(pk=request.POST.get("proxy_id")).first()
            if proxy:
                proxy.active = False
                proxy.save(update_fields=["active"])
                audit("crawler.proxy_deactivated", actor=request.user, target=proxy)
        elif action == "import":
            try:
                upload = request.FILES.get("csv")
                if upload and upload.size > 5 * 1024 * 1024:
                    raise ValueError("Proxy CSV must be 5 MB or smaller.")
                if upload:
                    from pathlib import Path
                    import tempfile

                    with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as temp_csv:
                        for chunk in upload.chunks():
                            temp_csv.write(chunk)
                        import_path = temp_csv.name
                    try:
                        call_command("load_proxies", import_path)
                    finally:
                        Path(import_path).unlink(missing_ok=True)
                else:
                    call_command("load_proxies", request.POST.get("csv_path") or settings.PROXY_CSV_PATH)
                audit("crawler.proxies_imported", actor=request.user,
                      metadata={"source": "configured_csv"})
                messages.success(request, "Proxy CSV imported.")
            except Exception as exc:
                if upload and "import_path" in locals():
                    from pathlib import Path
                    Path(import_path).unlink(missing_ok=True)
                messages.error(request, f"Proxy import failed: {exc}")
        return redirect("accounts:proxies")
    from django.core.cache import cache
    enabled = bool(cache.get("crawler:use_proxies", settings.USE_PROXIES))
    return render(request, "accounts/scraper/proxies.html", {
        "enabled": enabled, "proxies": Proxy.objects.all(),
        "proxy_count": Proxy.objects.count(),
        "proxy_csv_path": settings.PROXY_CSV_PATH,
    })
