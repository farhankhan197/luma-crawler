import requests, json, time
from bs4 import BeautifulSoup

ua = "LumaResearchCrawler/1.0 (+mailto:research@example.com)"
headers = {"User-Agent": ua}

def get_next_data(url):
    r = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
    print("Status:", r.status_code, "Final:", r.url)
    soup = BeautifulSoup(r.text, "lxml")
    tag = soup.find("script", id="__NEXT_DATA__")
    if not tag:
        print("No __NEXT_DATA__")
        return {}, r.url
    data = json.loads(tag.string)
    return data, r.url

def walk(d, prefix="", depth=0):
    if depth > 4:
        return
    if isinstance(d, dict):
        for k, v in list(d.items())[:8]:
            path = prefix + "." + k if prefix else k
            if isinstance(v, dict):
                print("  " * depth + path + " -> {" + str(len(v)) + " keys}")
                walk(v, path, depth + 1)
            elif isinstance(v, list):
                print("  " * depth + path + " -> [" + str(len(v)) + "]")
                if v and isinstance(v[0], dict):
                    walk(v[0], path + "[0]", depth + 1)
            else:
                print("  " * depth + path + " =", str(v)[:80])

# Event page
print("\n=== EVENT PAGE ===")
data, url = get_next_data("https://luma.com/wui8rm7g")
print("page:", data.get("page"))
walk(data.get("props", {}).get("pageProps", {}))
time.sleep(2)

# Discover page
print("\n=== DISCOVER PAGE ===")
data, url = get_next_data("https://luma.com/discover")
print("page:", data.get("page"))
walk(data.get("props", {}).get("pageProps", {}))
time.sleep(2)

# User page
print("\n=== HOST PAGE ===")
data, url = get_next_data("https://luma.com/user/sam")
print("page:", data.get("page"))
walk(data.get("props", {}).get("pageProps", {}))
