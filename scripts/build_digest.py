#!/usr/bin/env python3
"""Build the digest web page: everything new across all feeds, in one file.

Writes site/index.html plus the files that let it be added to an iPhone or
iPad home screen. Feeds that fail are skipped and listed at the end.
"""
import argparse
import datetime as dt
import json
import os
import re
import struct
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, fetch, load_sources, parse_feed, entry_time, entry_html, entry_link, strip_tags
from newsletters import fetch_newsletters
from epub_tools import clean_html

PER_SOURCE = 40
# Print periodicals keep their back issues on the page for much longer than the
# day-to-day window: about a quarter for weeklies, a year for everything slower.
BACK_DAYS = {"weekly": 90, "biweekly": 90}
BACK_DAYS_DEFAULT = 365
BACK_PER_SOURCE = 150
KEEP_TEXT = False        # set when building the artifact, which has an in-page reader
CHUNK_BYTES = 400_000    # article text is split into files of about this size
SEARCH_META = ('<meta name="claude:search" content="Reading Desk is a digest of new articles from '
               'influential magazines, journals and newsletters. Browse by day or by publication, '
               'filter by academia, tech or public life, search titles, and tap a headline to open '
               'the article. A plain reading list on a dark background; '
               'a feed reader or news digest.">\n')


def keep_days(src, days):
    """How many days of articles to keep for a source."""
    f = src.get("frequency")
    return max(days, BACK_DAYS.get(f, BACK_DAYS_DEFAULT)) if f else days


def load_previous(url):
    """Articles from the page as last published, keyed by source name, so back
    issues survive after they drop out of a feed. Returns {} if unavailable."""
    if url == "auto":
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if "/" not in repo:
            return {}
        owner, name = repo.split("/", 1)
        url = f"https://{owner.lower()}.github.io/{name}/"
    try:
        r = fetch(url)
        m = re.search(r'<script id="data" type="application/json">(.*?)</script>', r.text, re.S)
        if r.status_code != 200 or not m:
            return {}
        old = json.loads(m.group(1).replace("<\\/", "</"))
        out = {}
        for it in old["items"]:
            out.setdefault(old["sources"][it["s"]]["n"], []).append(it)
        return out
    except Exception as e:
        print(f"Previous page not used: {type(e).__name__}", file=sys.stderr)
        return {}


def collect(args):
    i, src, days, now = args
    since = now - dt.timedelta(days=keep_days(src, days))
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
            if KEEP_TEXT:
                item["_h"] = entry_html(e)   # full article, for the private artifact's reader
        items.append(item)
    items.sort(key=lambda x: -x["d"])
    return i, items[:BACK_PER_SOURCE if src.get("frequency") else PER_SOURCE], None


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
    ap.add_argument("--artifact", metavar="DIR",
                    help="also write a two-file version for publishing as a Claude artifact")
    ap.add_argument("--previous", metavar="URL",
                    help="address of the page as last published, to carry back issues forward; "
                         "'auto' works it out on GitHub Actions")
    args = ap.parse_args()

    global KEEP_TEXT
    KEEP_TEXT = bool(args.artifact)
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=args.days)
    sources = load_sources()
    with ThreadPoolExecutor(16) as ex:
        results = list(ex.map(collect, [(i, s, args.days, now) for i, s in enumerate(sources)]))

    items, failed, seen = [], [], set()
    for i, got, err in results:
        if err:
            failed.append(f"{sources[i]['name']} ({err})")
        for it in got:
            if it["u"] not in seen:
                seen.add(it["u"])
                items.append(it)

    # Carry forward back issues of periodicals that have dropped out of their feeds.
    carried = 0
    if args.previous:
        previous = load_previous(args.previous)
        for i, src in enumerate(sources):
            if not src.get("frequency"):
                continue
            floor = (now - dt.timedelta(days=keep_days(src, args.days))).timestamp()
            for it in previous.get(src["name"], []):
                url = it.get("u", "")
                if url.startswith(("http://", "https://")) and url not in seen and it.get("d", 0) >= floor:
                    seen.add(url)
                    items.append({**it, "s": i})
                    carried += 1
    # Older articles keep their title and date but drop the excerpt, to keep the page light.
    recent = since.timestamp()
    for it in items:
        if it["d"] < recent:
            it.pop("x", None)

    # Email newsletters from the dedicated mailbox, one source per sender.
    # Only the subject, a short excerpt and the issue's web link go on the page;
    # the full text is kept for the weekly EPUB.
    source_rows = []
    for s in sources:
        row = {"n": s["name"], "c": s["category"], "r": s["tier"], "g": s["tags"], "u": s["site"]}
        if s.get("frequency"):
            row["f"] = s["frequency"]
            row["a"] = s.get("archive") or s["site"]
        source_rows.append(row)
    mail_count, senders = 0, {}
    try:
        mails = fetch_newsletters(args.days)
    except Exception as e:
        mails = []
        failed.append(f"newsletter mailbox ({type(e).__name__}: {e})")
    for m in mails:
        if not m["url"] or m["url"] in seen:
            continue
        seen.add(m["url"])
        if m["sender"] not in senders:
            senders[m["sender"]] = len(source_rows)
            source_rows.append({"n": m["sender"], "c": "Email newsletters", "r": 1, "g": "",
                                "u": m["url"]})
        item = {"t": m["title"][:220], "u": m["url"], "s": senders[m["sender"]],
                "d": int(m["time"].timestamp()), "x": m["text"][:220]}
        if len(m["text"]) >= 2500:
            item["w"] = len(m["text"].split())
            if KEEP_TEXT:
                item["_h"] = m["html"]
        items.append(item)
        mail_count += 1
    items.sort(key=lambda x: -x["d"])
    # Full text never goes into the public page: take it out before anything is written.
    texts = {it["u"]: it.pop("_h") for it in items if "_h" in it}

    data = {
        "generated": int(now.timestamp()), "days": args.days,
        "sources": source_rows,
        "items": items,
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    site = ROOT / "site"
    site.mkdir(exist_ok=True)
    template = (ROOT / "web" / "template.html").read_text()
    (site / "index.html").write_text(
        template.replace("__SEARCH_META__", "").replace("__DATA__", blob))
    if args.artifact:
        art = Path(args.artifact)
        art.mkdir(parents=True, exist_ok=True)
        page = template.replace('<script id="data" type="application/json">__DATA__</script>\n', "")
        for line in ('<link rel="manifest" href="manifest.webmanifest">\n',
                     '<link rel="apple-touch-icon" href="icon-180.png">\n',
                     '<link rel="icon" href="icon-180.png">\n'):
            page = page.replace(line, "")
        page = page.replace("__SEARCH_META__", SEARCH_META)
        assert "__DATA__" not in page
        (art / "index.html").write_text(page)
        # Article text for the reader, packed into numbered files loaded on demand.
        text_dir = art / "text"
        if text_dir.exists():
            for old in text_dir.glob("*.json"):
                old.unlink()
        text_dir.mkdir(exist_ok=True)
        chunk_of, chunk, size, n = {}, {}, 0, 0

        def flush():
            nonlocal chunk, size, n
            if chunk:
                (text_dir / f"{n:03d}.json").write_text(
                    json.dumps(chunk, ensure_ascii=False, separators=(",", ":")))
                n += 1
                chunk, size = {}, 0

        for it in items:
            raw = texts.get(it["u"])
            if not raw:
                continue
            body = clean_html(raw, it["u"])
            if len(strip_tags(body)) < 2000:
                continue
            chunk[it["u"]] = body
            chunk_of[it["u"]] = n
            size += len(body.encode())
            if size >= CHUNK_BYTES:
                flush()
        flush()
        head = {k: v for k, v in data.items() if k != "items"}
        rows = [head] + [({**it, "c": chunk_of[it["u"]]} if it["u"] in chunk_of else it)
                         for it in items]
        print(f"Artifact: {len(chunk_of)} articles readable in the page, in {n} text files")
        (art / "data.json").write_text("[\n" + ",\n".join(
            json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n")
    (site / "manifest.webmanifest").write_text(json.dumps({
        "name": "Reading Desk", "short_name": "Reading Desk", "start_url": ".",
        "display": "standalone", "background_color": "#16150f", "theme_color": "#16150f",
        "icons": [{"src": "icon-180.png", "sizes": "180x180", "type": "image/png"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}]}, indent=1))
    (site / "icon-180.png").write_bytes(png(180))
    (site / "icon-512.png").write_bytes(png(512))
    (site / ".nojekyll").write_text("")

    active = len({it["s"] for it in items})
    back = sum(1 for it in items if it["d"] < recent)
    print(f"{len(items) - back} articles from the last {args.days} days, "
          f"from {active} of {len(source_rows)} sources")
    print(f"{back} older articles kept as back issues of periodicals "
          f"({carried} carried over from the last build)")
    if mail_count:
        print(f"{mail_count} of them from {len(senders)} email newsletters")
    if failed:
        print(f"{len(failed)} sources failed: " + "; ".join(failed))


if __name__ == "__main__":
    main()
