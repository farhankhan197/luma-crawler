import requests, json, time
from bs4 import BeautifulSoup
from pathlib import Path

ua = "LumaResearchCrawler/1.0 (+mailto:research@example.com)"
headers = {"User-Agent": ua}
fixtures_dir = Path("tests/fixtures")

def save(url, name):
    r = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
    print(f"{name}: {r.status_code} {r.url}")
    soup = BeautifulSoup(r.text, "lxml")
    tag = soup.find("script", id="__NEXT_DATA__")
    if tag:
        data = json.loads(tag.string)
        (fixtures_dir / f"{name}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"  Saved {name}.json")
        return data
    print(f"  No __NEXT_DATA__")
    return {}

save("https://luma.com/wui8rm7g", "event")
time.sleep(2)
save("https://luma.com/discover", "discover")
time.sleep(2)
save("https://luma.com/user/sam", "host")
time.sleep(2)
# Try a calendar/community page
save("https://luma.com/hackclub", "calendar")
print("Done")
