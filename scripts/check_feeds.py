#!/usr/bin/env python3
"""Check every feed address and report which ones work.

Usage:
  check_feeds.py                      check sources.yaml, print a report
  check_feeds.py --from-candidates F  build sources.yaml from a pipe-delimited
                                      candidates file, discovering feeds that
                                      are missing or broken
"""
import argparse
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, fetch, load_sources, parse_feed, entry_time, entry_html, text_len

COMMON_PATHS = ["feed/", "feed", "rss", "rss.xml", "feed.xml", "atom.xml", "index.xml", "rss/"]
LINK_RE = re.compile(r"<link\b[^>]*>", re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def probe(url):
    """Return a result dict for one feed URL, or None if it is not a usable feed."""
    try:
        r = fetch(url)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    d = parse_feed(r.content)
    if not d.entries:
        return None
    times = [t for t in (entry_time(e) for e in d.entries) if t]
    lens = sorted(text_len(entry_html(e)) for e in d.entries[:10])
    return {
        "feed": r.url if r.url.startswith("http") else url,
        "entries": len(d.entries),
        "latest": max(times).date().isoformat() if times else None,
        "median_chars": lens[len(lens) // 2],
    }


def discover(site):
    """Find a feed by reading the site's <link rel=alternate> tags, then common paths."""
    found = []
    try:
        r = fetch(site)
        if r.status_code == 200:
            for tag in LINK_RE.findall(r.text[:400000]):
                a = {k.lower(): (v1 or v2) for k, v1, v2 in ATTR_RE.findall(tag)}
                if "alternate" in a.get("rel", "").lower() and re.search(
                    r"rss|atom", a.get("type", ""), re.I
                ) and a.get("href"):
                    found.append(urljoin(r.url, a["href"]))
    except Exception:
        pass
    base = site if site.endswith("/") else site + "/"
    for u in found + [urljoin(base, p) for p in COMMON_PATHS]:
        if "comments" in u:
            continue
        res = probe(u)
        if res:
            return res
    return None


def check(src):
    res = probe(src["feed"]) if src.get("feed") else None
    how = "ok"
    if not res:
        res = discover(src["site"])
        how = "discovered" if res else "FAILED"
    return src, res, how


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-candidates")
    args = ap.parse_args()

    if args.from_candidates:
        srcs = []
        for line in Path(args.from_candidates).read_text().splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            cat, name, site, feed, tier, tags = line.split("|")
            srcs.append({"category": cat, "name": name, "site": site, "feed": feed,
                         "tier": int(tier), "tags": tags})
    else:
        srcs = load_sources(include_disabled=True)

    with ThreadPoolExecutor(16) as ex:
        results = list(ex.map(check, srcs))

    failed = 0
    for src, res, how in results:
        if res:
            if how == "discovered" or args.from_candidates:
                src["feed"] = res["feed"]
            # Feeds whose items carry the whole article can go straight into the EPUB.
            src["full_text"] = res["median_chars"] >= 2500
            stale = res["latest"] and res["latest"] < time.strftime(
                "%Y-%m-%d", time.gmtime(time.time() - 200 * 86400))
            print(f"{how:10} {src['name'][:38]:38} n={res['entries']:<4} latest={res['latest']} "
                  f"chars={res['median_chars']:<6}{' STALE' if stale else ''} {src['feed']}")
        else:
            failed += 1
            src["feed"] = ""
            print(f"{'FAILED':10} {src['name'][:38]:38} {src.get('site')}")
    print(f"\n{len(results) - failed} working, {failed} failed", file=sys.stderr)

    if args.from_candidates:
        out = {}
        for src, res, how in results:
            item = {"name": src["name"], "site": src["site"], "feed": src["feed"] or None,
                    "tier": src["tier"], "tags": src["tags"],
                    "full_text": bool(src.get("full_text"))}
            out.setdefault(src["category"], []).append(item)
        header = (
            "# Every publication the reading desk follows.\n"
            "# tier 1 = read closely, tier 2 = skim headlines.\n"
            "# tags: A = academia, T = tech, P = public life.\n"
            "# full_text: the feed carries whole articles (checked by scripts/check_feeds.py).\n"
            "# verse: true puts a source in the weekly EPUB for the PocketBook.\n"
            "# feed: null means the site has no working feed; it is skipped.\n\n"
        )
        (ROOT / "sources.yaml").write_text(
            header + yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=200))
    return 1 if failed and not args.from_candidates else 0


if __name__ == "__main__":
    sys.exit(main())
