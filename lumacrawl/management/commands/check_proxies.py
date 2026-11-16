"""
management command: check_proxies
Health-checks all active proxies against PROXY_HEALTHCHECK_URL.
Deactivates proxies that fail twice in a row.
"""
import logging
import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from lumacrawl.models import Proxy

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Health-check active proxies and update scores."

    def handle(self, *args, **options):
        url = getattr(settings, "PROXY_HEALTHCHECK_URL", "https://httpbin.org/ip")
        contact = getattr(settings, "CRAWLER_CONTACT_EMAIL", "admin@example.com")
        headers = {"User-Agent": f"LumaResearchCrawler/1.0 (+mailto:{contact})"}
        timeout = 10

        proxies_qs = Proxy.objects.filter(active=True, protocol__in=["http", "https"])
        total = proxies_qs.count()
        self.stdout.write(f"Checking {total} active proxies against {url} ...")

        passed = failed = deactivated = 0

        for proxy in proxies_qs:
            proxies_dict = {proxy.protocol: proxy.url}
            try:
                resp = requests.get(url, proxies=proxies_dict, headers=headers, timeout=timeout)
                if resp.status_code == 200:
                    proxy.consecutive_failures = 0
                    proxy.success_count += 1
                    proxy.score = min(1.0, proxy.score + 0.1)
                    proxy.save(update_fields=["consecutive_failures", "success_count", "score"])
                    passed += 1
                else:
                    raise requests.RequestException(f"HTTP {resp.status_code}")
            except requests.RequestException as exc:
                proxy.consecutive_failures += 1
                proxy.fail_count += 1
                proxy.score = max(0.0, proxy.score - 0.2)
                if proxy.consecutive_failures >= 2:
                    proxy.active = False
                    deactivated += 1
                    logger.info("Deactivated proxy %s: %s", proxy, exc)
                proxy.save(update_fields=["consecutive_failures", "fail_count", "score", "active"])
                failed += 1
            time.sleep(0.5)  # polite delay between health checks

        self.stdout.write(self.style.SUCCESS(
            f"Check complete: {passed} passed, {failed} failed, {deactivated} deactivated."
        ))
