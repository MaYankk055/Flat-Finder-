"""Polite, cached, resumable Magicbricks crawler.

usage: python mb_crawl.py list <city> [max_pages]     # list pages -> out/<city>/mb_index.json
       python mb_crawl.py projects <city> [limit]     # project pages -> out/<city>/mb_projects.json
<city> is a key in data/cities.json (default ahmedabad-gandhinagar).
"""
import gzip
import hashlib
import json
import pathlib
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import mb_parse

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "mb"
OUT = ROOT / "out"
CITIES = json.loads((ROOT.parent / "data" / "cities.json").read_text())
CITY = next((a for a in sys.argv[1:] if a in CITIES), "ahmedabad-gandhinagar")
CFG = CITIES[CITY]
_MB = CFG.get("magicbricks")
_SLUGS = [_MB] if isinstance(_MB, str) else list(_MB or [])
def _list_url_template(slug):
    if slug.startswith("http"):
        return slug
    if "-projects-" in slug:
        return f"https://www.magicbricks.com/{slug}-nprid/page-{{}}"
    return f"https://www.magicbricks.com/residential-projects-in-{slug}-nprid/page-{{}}"


LIST_URLS = [_list_url_template(s) for s in _SLUGS]
OUT = OUT / CITY
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
DELAY = 0.5


def cache_path(url):
    return CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".html.gz")


def fetch_batch(urls, batch_size=10):
    """Fetch uncached URLs in reused HTTP/2 curl batches over IPv4 and cache as .html.gz."""
    CACHE.mkdir(parents=True, exist_ok=True)
    todo = [u for u in urls if not (cache_path(u).exists() and cache_path(u).stat().st_size > 2000)]
    for i in range(0, len(todo), batch_size):
        chunk = todo[i:i + batch_size]
        tmps = [CACHE / f".tmp_{hashlib.sha1(u.encode()).hexdigest()}.html" for u in chunk]
        cmd = [
            "curl", "-4", "-sS", "-L", "--max-time", "45",
            "-A", UA,
            "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "-H", "Accept-Language: en-US,en;q=0.9",
        ]
        for u, t in zip(chunk, tmps):
            cmd += [u, "-o", str(t)]
        subprocess.run(cmd, capture_output=True)
        for u, t in zip(chunk, tmps):
            if t.exists() and t.stat().st_size > 8000:
                html = t.read_text("utf-8", "ignore")
                if "We'll be back soon!" not in html[:1000]:
                    cache_path(u).write_bytes(gzip.compress(html.encode("utf-8"), 9))
            t.unlink(missing_ok=True)
        time.sleep(DELAY)


def fetch(url):
    f = cache_path(url)
    if f.exists() and f.stat().st_size > 2000:
        return gzip.decompress(f.read_bytes()).decode("utf-8", "ignore")
    for attempt in range(4):
        fetch_batch([url], batch_size=1)
        if f.exists() and f.stat().st_size > 2000:
            return gzip.decompress(f.read_bytes()).decode("utf-8", "ignore")
        time.sleep(2 * (attempt + 1))
    return None


def crawl_list(max_pages=None):
    OUT.mkdir(parents=True, exist_ok=True)
    idx_file = OUT / "mb_index.json"
    projects = {}
    if idx_file.exists():
        try:
            for p in json.loads(idx_file.read_text()):
                if p.get("mb_id"):
                    projects[p["mb_id"]] = p
        except Exception:
            pass
    total_reported = 0
    for list_tpl in LIST_URLS:
        first = fetch(list_tpl.format(1))
        if not first:
            continue
        total = mb_parse.parse_total(first) or 0
        total_reported += total
        pages = max(1, -(-total // 20)) if total else 1
        if max_pages:
            pages = min(pages, max_pages)
        urls = [list_tpl.format(n) for n in range(1, pages + 1)]
        for i in range(0, len(urls), 20):
            batch = urls[i:i + 20]
            fetch_batch(batch, batch_size=20)
            for u in batch:
                html = fetch(u)
                if not html:
                    continue
                for c in mb_parse.parse_list_page(html):
                    projects[c["psmid"]] = mb_parse.card_to_project(c)
            print(f"list {min(i + 20, pages)}/{pages}: {len(projects)} projects", flush=True)
            (OUT / "mb_index.json").write_text(json.dumps(list(projects.values()), indent=0))
    (OUT / "mb_index.json").write_text(json.dumps(list(projects.values()), indent=0))
    print("total reported", total_reported, "collected", len(projects))


def crawl_projects(limit=None):
    index = json.loads((OUT / "mb_index.json").read_text())
    if limit:
        index = index[:limit]
    out_file = OUT / "mb_projects.json"
    existing = {}
    if out_file.exists():
        try:
            for p in json.loads(out_file.read_text()):
                if p.get("mb_id") and p.get("lat") is not None:
                    existing[p["mb_id"]] = p
        except Exception:
            pass

    pending = [p for p in index if p["mb_id"] not in existing]
    print(f"projects: {len(index)} target, {len(existing)} cached, {len(pending)} to fetch", flush=True)

    batches = [pending[i:i + 5] for i in range(0, len(pending), 5)]
    done_urls = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        for done_batch in ex.map(lambda b: (fetch_batch([p["url"] for p in b], 5), b)[1], batches):
            done_urls += len(done_batch)
            if done_urls % 60 == 0 or done_urls >= len(pending):
                print(f"fetched {done_urls}/{len(pending)}", flush=True)
                out = _merge_projects(index, existing)
                out_file.write_text(json.dumps(out, indent=0))
    # Retry any missed URLs gently one more time
    still_missing = [p["url"] for p in pending if not cache_path(p["url"]).exists()]
    if still_missing:
        print(f"retrying {len(still_missing)} missed project pages...", flush=True)
        for i in range(0, len(still_missing), 5):
            fetch_batch(still_missing[i:i + 5], 5)
            time.sleep(1.5)

    out = _merge_projects(index, existing)
    out_file.write_text(json.dumps(out, indent=0))
    print(f"saved {len(out)} projects ({sum(1 for p in out if p.get('lat') is not None)} geolocated)")


def _merge_projects(index, existing):
    out = []
    for p in index:
        if p["mb_id"] in existing:
            out.append(existing[p["mb_id"]])
            continue
        f = cache_path(p["url"])
        html = gzip.decompress(f.read_bytes()).decode("utf-8", "ignore") if f.exists() and f.stat().st_size > 2000 else None
        try:
            detail = mb_parse.parse_project_page(html) if html else {}
        except Exception as e:
            print("  parse failed", p["url"], e, flush=True)
            detail = {}
        out.append({**p, **{k: v for k, v in detail.items() if v not in (None, [], "")}})
    return out


if __name__ == "__main__":
    if not LIST_URLS:
        raise SystemExit(f"No Magicbricks feed is configured for {CITY}; use a source you are authorized to collect.")
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "projects"):
        raise SystemExit("usage: python mb_crawl.py [list|projects] [city] [limit]")
    num = next((int(a) for a in sys.argv[2:] if a.isdigit()), None)
    if sys.argv[1] == "list":
        crawl_list(num)
    else:
        crawl_projects(num)
