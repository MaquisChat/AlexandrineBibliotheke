#!/usr/bin/env python3
"""Build the digest web page: everything new across all feeds, in one file.

Writes site/index.html plus the files that let it be added to an iPhone or
iPad home screen. Feeds that fail are skipped and listed at the end.
"""
import argparse
import datetime as dt
import json
import struct
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, fetch, load_sources, parse_feed, entry_time, entry_html, entry_link, strip_tags

PER_SOURCE = 40


def collect(args):
    i, src, since, now = args
    try:
        r = fetch(src["feed"])
        if r.status_code != 200:
            return i, [], f"HTTP {r.status_code}"
        d = parse_feed(r.content)
    except Exception as e:
        return i, [], type(e).__name__
    if not d.entries:
        return i, [], "no entries"
    items = []
    for e in d.entries:
        t = entry_time(e)
        url, title = entry_link(e, src["site"]), strip_tags(e.get("title", ""))
        if not t or t < since or t > now + dt.timedelta(days=1) or not title:
            continue
        if not url:
            continue
        text = strip_tags(entry_html(e))
        item = {"t": title[:220], "u": url, "s": i, "d": int(t.timestamp()),
                "x": text[:220]}
        if len(text) >= 2500:
            item["w"] = len(text.split())
        items.append(item)
    items.sort(key=lambda x: -x["d"])
    return i, items[:PER_SOURCE], None


def png(size, bg=(138, 42, 28), fg=(247, 244, 238)):
    """A plain home-screen icon: an open book drawn as two pale pages."""
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            u, v = x / size, y / size
            page = 0.26 < v < 0.74 and (0.18 < u < 0.47 or 0.53 < u < 0.82)
            row += bytes(fg if page else bg)
        rows.append(bytes(row))

    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    args = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=args.days)
    sources = load_sources()
    with ThreadPoolExecutor(16) as ex:
        results = list(ex.map(collect, [(i, s, since, now) for i, s in enumerate(sources)]))

    items, failed, seen = [], [], set()
    for i, got, err in results:
        if err:
            failed.append(f"{sources[i]['name']} ({err})")
        for it in got:
            if it["u"] not in seen:
                seen.add(it["u"])
                items.append(it)
    items.sort(key=lambda x: -x["d"])

    data = {
        "generated": int(now.timestamp()), "days": args.days,
        "sources": [{"n": s["name"], "c": s["category"], "r": s["tier"], "g": s["tags"],
                     "u": s["site"]} for s in sources],
        "items": items,
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    site = ROOT / "site"
    site.mkdir(exist_ok=True)
    template = (ROOT / "web" / "template.html").read_text()
    (site / "index.html").write_text(template.replace("__DATA__", blob))
    (site / "manifest.webmanifest").write_text(json.dumps({
        "name": "Reading Desk", "short_name": "Reading Desk", "start_url": ".",
        "display": "standalone", "background_color": "#f7f4ee", "theme_color": "#8a2a1c",
        "icons": [{"src": "icon-180.png", "sizes": "180x180", "type": "image/png"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}]}, indent=1))
    (site / "icon-180.png").write_bytes(png(180))
    (site / "icon-512.png").write_bytes(png(512))
    (site / ".nojekyll").write_text("")

    active = len({it["s"] for it in items})
    print(f"{len(items)} articles from {active} of {len(sources)} sources in the last {args.days} days")
    if failed:
        print(f"{len(failed)} feeds failed: " + "; ".join(failed))


if __name__ == "__main__":
    main()
