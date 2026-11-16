import os, json, django
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.environ["DATABASE_URL"] = "sqlite:///db.sqlite3"
django.setup()

from pathlib import Path
from crawler.urls import classify_page
from crawler.parsers.event import parse_event
from crawler.parsers.host import parse_host
from crawler.parsers.discover import parse_discover

fixtures = Path("tests/fixtures")

for name in ["event", "discover", "host"]:
    data = json.loads((fixtures / (name + ".json")).read_text())
    kind = classify_page(data)
    print("\n--- " + name + ".json -> classified as: " + kind)
    
    if kind == "event":
        r = parse_event(data)
        print("  luma_id:", r["luma_id"])
        print("  name:", r["name"])
        print("  start_at:", r["start_at"])
        print("  city:", r["city"])
        print("  hosts:", len(r["hosts"]))
        print("  calendar_id:", r["calendar_luma_id"])
        if r["hosts"]:
            print("  host[0]:", r["hosts"][0].get("luma_id"), r["hosts"][0].get("name"))
    elif kind == "discover":
        r = parse_discover(data)
        print("  cities:", len(r["cities"]))
        print("  categories:", len(r["categories"]))
        print("  events:", len(r["events"]))
        if r["cities"]:
            print("  city[0]:", r["cities"][0])
        if r["categories"]:
            print("  cat[0]:", r["categories"][0])
    elif kind == "host":
        r = parse_host(data)
        print("  luma_id:", r["luma_id"])
        print("  slug:", r["slug"])
        print("  name:", r["name"])
        print("  events:", len(r["events"]))
