#!/usr/bin/env python3
"""Build the weekly EPUB for the PocketBook from sources marked `verse: true`.

Only feeds that carry whole articles are used, so nothing in the book is a
teaser. Use --send to email the result to the device.
"""
import argparse
import datetime as dt
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, fetch, load_sources, parse_feed, entry_time, entry_html, entry_link, text_len
from newsletters import fetch_newsletters
from epub_tools import clean_html, make_epub, send_files

MIN_CHARS = 2500   # shorter entries are teasers, link posts or paid previews


def collect(src, since, per_source):
    try:
        d = parse_feed(fetch(src["feed"]).content)
    except Exception as e:
        print(f"skip {src['name']}: {e}", file=sys.stderr)
        return src, []
    arts = []
    for e in d.entries:
        t = entry_time(e)
        body = entry_html(e)
        if not t or t < since or text_len(body) < MIN_CHARS:
            continue
        arts.append({"title": e.get("title", "Untitled"), "source": src["name"],
                     "author": e.get("author", ""), "date": t.strftime("%-d %b %Y"),
                     "url": entry_link(e, src["site"]),
                     "html": clean_html(body, entry_link(e, src["site"])),
                     "chars": text_len(body), "time": t})
    # Keep the longest pieces when a source publishes more than the cap.
    arts = sorted(arts, key=lambda a: -a["chars"])[:per_source]
    return src, sorted(arts, key=lambda a: a["time"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--per-source", type=int, default=3)
    ap.add_argument("--send", action="store_true")
    args = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=args.days)
    sources = [s for s in load_sources() if s.get("verse")]
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda s: collect(s, since, args.per_source), sources))

    sections = [(src["name"], arts) for src, arts in results if arts]

    # Email newsletters from the dedicated mailbox, in full, one section per sender.
    by_sender = {}
    try:
        mails = fetch_newsletters(args.days)
    except Exception as e:
        mails = []
        print(f"Newsletter mailbox skipped: {type(e).__name__}: {e}", file=sys.stderr)
    for m in reversed(mails):
        if len(m["text"]) < 1500:
            continue   # receipts, confirmations, one-line notices
        by_sender.setdefault(m["sender"], []).append({
            "title": m["title"], "source": m["sender"], "author": "",
            "date": m["time"].strftime("%-d %b %Y"), "url": m["url"],
            "html": clean_html(m["html"], m["url"]), "chars": len(m["text"])})
    sections += list(by_sender.items())
    if not sections:
        print("No new full-text articles this week.")
        return
    path = ROOT / "out" / f"reading-desk-{now:%Y-%m-%d}.epub"
    n = make_epub(f"Reading Desk, {now:%-d %B %Y}", sections, path)
    words = sum(a["chars"] for _, arts in sections for a in arts) // 6
    print(f"{path.name}: {n} articles from {len(sections)} publications, about {words:,} words")
    if args.send and not send_files([path], subject="Weekly reading"):
        sys.exit(1)


if __name__ == "__main__":
    main()
