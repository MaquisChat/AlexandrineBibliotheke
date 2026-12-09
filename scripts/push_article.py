#!/usr/bin/env python3
"""Turn one web article into an EPUB and email it to the PocketBook.

  push_article.py URL [--send]

The page is fetched without any login, so a paywalled article yields only the
part the site shows to everyone. The script refuses to send near-empty results.
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

import trafilatura

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, fetch, slug, text_len
from epub_tools import clean_html, make_epub, send_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--send", action="store_true")
    args = ap.parse_args()
    if not args.url.startswith(("http://", "https://")):
        sys.exit("Not a web address: " + args.url)

    r = fetch(args.url)
    if r.status_code != 200:
        sys.exit(f"Could not fetch the page (HTTP {r.status_code}).")
    body = trafilatura.extract(r.text, url=args.url, output_format="html",
                               include_links=True, include_images=False, favor_recall=True)
    meta = trafilatura.extract_metadata(r.text, default_url=args.url)
    body = clean_html(body or "", args.url)
    chars = text_len(body)
    if chars < 800:
        sys.exit(f"Only {chars} characters of article text found; the page is probably "
                 "paywalled or needs a browser. Nothing sent.")

    title = (meta.title if meta and meta.title else None) or args.url
    art = {"title": title, "source": (meta.sitename if meta else "") or "",
           "author": (meta.author if meta else "") or "",
           "date": (meta.date if meta else "") or dt.date.today().isoformat(),
           "url": args.url, "html": body}
    path = ROOT / "out" / f"{slug(title)[:70] or 'article'}.epub"
    make_epub(title, [(None, [art])], path, author=art["author"] or art["source"] or "Reading Desk")
    print(f"{path.name}: {chars // 6:,} words")
    if args.send and not send_files([path], subject="Article"):
        sys.exit(1)


if __name__ == "__main__":
    main()
