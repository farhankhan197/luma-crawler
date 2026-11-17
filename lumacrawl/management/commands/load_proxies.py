"""
management command: load_proxies <csv_path>
Reads the Free_Proxy_List CSV, filters it, and upserts Proxy rows.

CSV columns: ip, anonymityLevel, asn, country, isp, latency, org,
             port, protocols, speed, upTime, upTimeSuccessCount,
             upTimeTryCount, updated_at, responseTime

Filter rules (from spec):
  - Keep elite + anonymous; drop transparent
  - Keep http + https; skip socks4 + socks5
  - Initial score = upTimeSuccessCount / upTimeTryCount
"""
import csv
import logging

from django.core.management.base import BaseCommand, CommandError

from lumacrawl.models import Proxy

logger = logging.getLogger(__name__)

ALLOWED_ANONYMITY = {"elite", "anonymous"}
ALLOWED_PROTOCOLS = {"http", "https"}


class Command(BaseCommand):
    help = "Load and filter a proxy CSV into the Proxy table."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=str, help="Path to the proxy CSV file.")
        parser.add_argument("--dry-run", action="store_true", help="Validate and count rows without database writes.")

    def handle(self, *args, **options):
        path = options["csv_path"]
        try:
            with open(path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
        except OSError as exc:
            raise CommandError(f"Cannot read CSV: {exc}") from exc

        inserted = updated = skipped = 0
        proxies_to_upsert = []

        for row in rows:
            ip = row.get("ip", "").strip()
            port_str = row.get("port", "").strip()
            protocols_str = row.get("protocols", "").strip().lower()
            anonymity = row.get("anonymityLevel", "").strip().lower()

            if not ip or not port_str:
                skipped += 1
                continue

            try:
                port = int(port_str)
            except ValueError:
                skipped += 1
                continue

            # Anonymity filter
            if anonymity not in ALLOWED_ANONYMITY:
                skipped += 1
                continue

            # Protocol filter
            protocols = [p.strip() for p in protocols_str.split(",") if p.strip()]
            allowed = [p for p in protocols if p in ALLOWED_PROTOCOLS]
            if not allowed:
                skipped += 1
                continue

            # Initial score
            try:
                success = float(row.get("upTimeSuccessCount", 0) or 0)
                total = float(row.get("upTimeTryCount", 1) or 1)
                score = success / total if total > 0 else 0.5
            except (ValueError, ZeroDivisionError):
                score = 0.5

            country = row.get("country", "").strip()[:5]

            for protocol in allowed:
                proxies_to_upsert.append({
                    "host": ip,
                    "port": port,
                    "protocol": protocol,
                    "country": country,
                    "anonymity": anonymity,
                    "score": score,
                })

        if options["dry_run"]:
            inserted = len(proxies_to_upsert)
            self.stdout.write(self.style.SUCCESS(
                f"Dry run: {inserted} eligible protocol rows; {skipped} invalid/transparent/SOCKS rows skipped."
            ))
            return

        # Upsert
        for p in proxies_to_upsert:
            obj, created = Proxy.objects.update_or_create(
                host=p["host"], port=p["port"], protocol=p["protocol"],
                defaults={
                    "country": p["country"],
                    "anonymity": p["anonymity"],
                    "score": p["score"],
                    "active": True,
                },
            )
            if created:
                inserted += 1
            else:
                updated += 1

        self.stdout.write(self.style.SUCCESS(
            f"Proxies loaded: {inserted} inserted, {updated} updated, {skipped} skipped "
            f"(transparent/SOCKS/invalid filtered out)."
        ))
