#!/usr/bin/env python3
"""Write the import files for a feed reader app from sources.yaml.

  out/reading-desk.opml         every source with a feed, one folder per category
  out/reading-desk-tier1.opml   only the tier 1 sources, for a lighter start
"""
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, load_sources


def opml(sources, title):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<opml version="2.0">',
             f"  <head><title>{title}</title></head>", "  <body>"]
    by_cat = {}
    for s in sources:
        by_cat.setdefault(s["category"], []).append(s)
    for cat, items in by_cat.items():
        lines.append(f"    <outline text={quoteattr(cat)} title={quoteattr(cat)}>")
        for s in items:
            lines.append(
                f"      <outline type=\"rss\" text={quoteattr(s['name'])} title={quoteattr(s['name'])} "
                f"xmlUrl={quoteattr(s['feed'])} htmlUrl={quoteattr(s['site'])}/>")
        lines.append("    </outline>")
    lines += ["  </body>", "</opml>", ""]
    return "\n".join(lines)


def main():
    sources = load_sources()
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / "reading-desk.opml").write_text(opml(sources, "Reading Desk"))
    tier1 = [s for s in sources if s["tier"] == 1]
    (out / "reading-desk-tier1.opml").write_text(opml(tier1, "Reading Desk (tier 1)"))
    print(f"{len(sources)} feeds in reading-desk.opml, {len(tier1)} in reading-desk-tier1.opml")


if __name__ == "__main__":
    main()
