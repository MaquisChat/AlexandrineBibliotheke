"""Shared helpers: loading sources, fetching, and reading feed entries."""
import calendar
import datetime as dt
import re
from pathlib import Path
from urllib.parse import urljoin

import feedparser
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
UA = "Mozilla/5.0 (compatible; reading-desk feed reader)"
TAG_NAMES = {"A": "Academia", "T": "Tech", "P": "Public life"}

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept": "*/*"})


def fetch(url, timeout=25):
    return _session.get(url, timeout=timeout, allow_redirects=True)


def parse_feed(content):
    return feedparser.parse(content)


def load_sources(include_disabled=False):
    """Flatten sources.yaml into a list of dicts, each carrying its category."""
    data = yaml.safe_load((ROOT / "sources.yaml").read_text())
    out = []
    for category, items in data.items():
        for item in items:
            if not item.get("feed") and not include_disabled:
                continue
            out.append({**item, "category": category})
    return out


def entry_time(e):
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(key)
        if t:
            try:
                return dt.datetime.fromtimestamp(calendar.timegm(t), dt.timezone.utc)
            except (ValueError, OverflowError):
                pass
    return None


def entry_html(e):
    """The longest body the feed gives for an entry."""
    best = ""
    for c in e.get("content", []) or []:
        if len(c.get("value", "")) > len(best):
            best = c["value"]
    summary = e.get("summary", "") or ""
    return best if len(best) >= len(summary) else summary


def entry_link(e, base):
    """An entry's address as an absolute URL (some feeds give site-relative links)."""
    link = urljoin(base, e.get("link", "") or "")
    return link if link.startswith(("http://", "https://")) else ""


def strip_tags(html):
    text = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", html or "")
    text = re.sub(r"<[^>]+>", " ", text)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&#8217;", "'"), ("&#8220;", '"'),
                 ("&#8221;", '"'), ("&quot;", '"'), ("&#39;", "'"), ("&lt;", "<"), ("&gt;", ">")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def text_len(html):
    return len(strip_tags(html))


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
