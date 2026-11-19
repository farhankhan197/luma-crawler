"""scratch/backfill_worker_subprocess.py

Worker subprocess for real OS process kill-and-resume verification.
"""
import os
import sys
import time
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

if len(sys.argv) < 3:
    print("Usage: backfill_worker_subprocess.py <db_path> <mode:page1|resume>")
    sys.exit(1)

db_path = str(Path(sys.argv[1]).resolve())
mode = sys.argv[2]

os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django

django.setup()

from django.conf import settings
from django.db import connection

connection.close()
settings.DATABASES["default"]["NAME"] = db_path

from scrapy.http import Request, TextResponse

from crawler.items import EventItem, FrontierItem
from crawler.pipelines import EventPipeline, FrontierPipeline
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlTarget

fixtures_dir = repo_root / "tests" / "fixtures" / "live"
cal_id = "cal-fixture-calendar-calendar"
spider = LumaSpider()
event_pipeline = EventPipeline()
frontier_pipeline = FrontierPipeline()

target = CrawlTarget.objects.filter(luma_id=cal_id, kind=CrawlTarget.KIND_CALENDAR_HISTORY).first()
if not target:
    print("Target not found", flush=True)
    sys.exit(2)

if mode == "page1":
    p1_text = (fixtures_dir / "api_calendar_past_page1.json").read_text(encoding="utf-8")
    req = Request(url=target.url)
    resp = TextResponse(
        url=target.url,
        status=200,
        headers={"Content-Type": b"application/json"},
        body=p1_text.encode("utf-8"),
        encoding="utf-8",
        request=req,
    )
    resp.meta.update({
        "target_id": target.id,
        "target_url": target.url,
        "target_kind": target.kind,
        "target_luma_id": target.luma_id,
        "sweep_route": "calendar",
        "sweep_api_id": cal_id,
        "sweep_period": "past",
        "depth": 1,
        "is_backfilled": True,
    })
    for item in spider.parse(resp):
        if isinstance(item, EventItem):
            event_pipeline.process_item(item, spider)
        elif isinstance(item, FrontierItem):
            frontier_pipeline.process_item(item, spider)

    # Signal checkpoint reached
    print("READY_FOR_KILL", flush=True)
    # Sleep to await real OS kill from parent process
    time.sleep(30)
    sys.exit(0)

elif mode == "resume":
    target.refresh_from_db()
    cursor = target.cursor
    if cursor != "cursor-calendar-2":
        print(f"ERROR: Expected cursor-calendar-2, got {cursor}", flush=True)
        sys.exit(3)

    p2_text = (fixtures_dir / "api_calendar_past_page2.json").read_text(encoding="utf-8")
    req = Request(url=target.url)
    resp = TextResponse(
        url=target.url,
        status=200,
        headers={"Content-Type": b"application/json"},
        body=p2_text.encode("utf-8"),
        encoding="utf-8",
        request=req,
    )
    resp.meta.update({
        "target_id": target.id,
        "target_url": target.url,
        "target_kind": target.kind,
        "target_luma_id": target.luma_id,
        "sweep_route": "calendar",
        "sweep_api_id": cal_id,
        "sweep_period": "past",
        "depth": 1,
        "is_backfilled": True,
        "pagination_cursor": cursor,
    })
    for item in spider.parse(resp):
        if isinstance(item, EventItem):
            event_pipeline.process_item(item, spider)
        elif isinstance(item, FrontierItem):
            frontier_pipeline.process_item(item, spider)

    print("RESUME_COMPLETED", flush=True)
    sys.exit(0)
