"""tests/test_proxies.py — Proxy filtering, cooldown, and scoring."""
import pytest
from lumacrawl.models import Proxy
from datetime import timedelta
from django.utils import timezone


@pytest.mark.django_db
class TestProxyFiltering:
    def test_load_proxies_filters_transparent(self, tmp_path):
        """Transparent proxies must be excluded."""
        csv_file = tmp_path / "proxies.csv"
        csv_file.write_text(
            "ip,anonymityLevel,asn,country,isp,latency,org,port,protocols,speed,upTime,upTimeSuccessCount,upTimeTryCount,updated_at,responseTime\n"
            "1.2.3.4,transparent,AS1,US,ISP,100,,3128,http,100,90,90,100,2026-01-01,100\n"
            "5.6.7.8,elite,AS2,UK,ISP2,50,,8080,http,200,80,80,100,2026-01-01,50\n"
        )
        from io import StringIO
        from django.core.management import call_command
        call_command("load_proxies", str(csv_file), stdout=StringIO())
        assert not Proxy.objects.filter(host="1.2.3.4").exists()
        assert Proxy.objects.filter(host="5.6.7.8").exists()

    def test_load_proxies_filters_socks(self, tmp_path):
        """SOCKS proxies must be excluded."""
        csv_file = tmp_path / "proxies.csv"
        csv_file.write_text(
            "ip,anonymityLevel,asn,country,isp,latency,org,port,protocols,speed,upTime,upTimeSuccessCount,upTimeTryCount,updated_at,responseTime\n"
            "9.8.7.6,elite,AS3,DE,ISP3,200,,1080,socks5,100,70,70,100,2026-01-01,200\n"
        )
        from io import StringIO
        from django.core.management import call_command
        call_command("load_proxies", str(csv_file), stdout=StringIO())
        assert not Proxy.objects.filter(host="9.8.7.6").exists()

    def test_initial_score_from_uptime(self, tmp_path):
        csv_file = tmp_path / "proxies.csv"
        csv_file.write_text(
            "ip,anonymityLevel,asn,country,isp,latency,org,port,protocols,speed,upTime,upTimeSuccessCount,upTimeTryCount,updated_at,responseTime\n"
            "10.0.0.1,anonymous,AS4,FR,ISP4,80,,8888,https,150,80,80,100,2026-01-01,80\n"
        )
        from io import StringIO
        from django.core.management import call_command
        call_command("load_proxies", str(csv_file), stdout=StringIO())
        proxy = Proxy.objects.get(host="10.0.0.1")
        assert abs(proxy.score - 0.80) < 0.01


@pytest.mark.django_db
class TestProxyCooldown:
    def test_cooldown_set_on_failure(self):
        from crawler.middlewares import ProxyMiddleware
        proxy = Proxy.objects.create(host="11.0.0.1", port=8080, protocol="http", anonymity="elite", score=0.5)
        mw = ProxyMiddleware(use_proxies=True)
        for _ in range(4):
            mw._on_failure(proxy.pk)
        proxy.refresh_from_db()
        assert proxy.cooldown_until is not None
        assert proxy.active is True

    def test_deactivated_after_5_failures(self):
        from crawler.middlewares import ProxyMiddleware
        proxy = Proxy.objects.create(host="12.0.0.1", port=8080, protocol="http", anonymity="elite", score=0.5)
        mw = ProxyMiddleware(use_proxies=True)
        for _ in range(5):
            mw._on_failure(proxy.pk)
        proxy.refresh_from_db()
        assert proxy.active is False

    def test_direct_fallback_when_all_in_cooldown(self):
        """_pick_proxy returns None when all proxies are in cooldown."""
        from crawler.middlewares import ProxyMiddleware
        # Put all proxies in cooldown
        Proxy.objects.update(cooldown_until=timezone.now() + timedelta(hours=1))
        result = ProxyMiddleware._pick_proxy()
        assert result is None
