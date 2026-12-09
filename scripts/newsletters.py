#!/usr/bin/env python3
"""Read email newsletters from a dedicated mailbox, so they join the digest
page and the weekly EPUB alongside the feeds.

Settings come from the environment:
  IMAP_HOST    the mailbox's IMAP server, e.g. imap.gmail.com   (required)
  IMAP_USER    mailbox login       (falls back to SMTP_USER)
  IMAP_PASS    mailbox password    (falls back to SMTP_PASS)
  IMAP_FOLDER  folder or label to read, default INBOX

The mailbox is opened read-only: nothing is deleted or marked as read.
Run this file directly to list what would be picked up.
"""
import datetime as dt
import email
import email.policy
import email.utils
import imaplib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import strip_tags

VIEW_ONLINE = re.compile(
    r"view (this )?(email |post |it )?(in|on) (your |the |a )?(browser|web)|read (it )?online|"
    r"view online|read in app|open in browser|web version", re.I)
LINK = re.compile(r"""<a\b[^>]*?href\s*=\s*["'](https?://[^"']+)["'][^>]*>(.*?)</a>""", re.I | re.S)


def configured():
    return bool(os.environ.get("IMAP_HOST")
                and (os.environ.get("IMAP_USER") or os.environ.get("SMTP_USER"))
                and (os.environ.get("IMAP_PASS") or os.environ.get("SMTP_PASS")))


def _web_url(msg, html):
    """The newsletter's own web address for this issue, if the email gives one."""
    for header in ("List-Post", "List-Archive"):
        m = re.search(r"<(https?://[^>]+)>", msg.get(header, "") or "")
        # A bare site address is not a link to this issue.
        if m and header == "List-Post" and re.search(r"https?://[^/]+/.+", m.group(1)):
            return m.group(1)
    for url, label in LINK.findall(html or ""):
        if VIEW_ONLINE.search(strip_tags(label)):
            return url.replace("&amp;", "&")
    return ""


def parse_message(raw):
    """Turn one raw email into a dict, or None if it has no usable body."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    try:
        when = email.utils.parsedate_to_datetime(msg.get("Date", ""))
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None
    part = msg.get_body(preferencelist=("html", "plain"))
    if part is None:
        return None
    try:
        body = part.get_content()
    except (LookupError, UnicodeError):
        return None
    if part.get_content_type() == "text/plain":
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        body = "".join("<p>" + p.replace("&", "&amp;").replace("<", "&lt;") + "</p>" for p in paras)
    name, addr = email.utils.parseaddr(msg.get("From", ""))
    return {
        "sender": (name or addr or "Newsletter").strip(),
        "address": addr.lower(),
        "title": strip_tags(msg.get("Subject", "") or "") or "(no subject)",
        "time": when.astimezone(dt.timezone.utc),
        "url": _web_url(msg, body),
        "html": body,
        "text": strip_tags(body),
        "id": (msg.get("Message-ID", "") or "").strip("<> "),
    }


def fetch_newsletters(days):
    """Every email in the mailbox from the last `days` days, newest first.
    Returns [] when no mailbox is configured."""
    if not configured():
        return []
    user = os.environ.get("IMAP_USER") or os.environ["SMTP_USER"]
    password = os.environ.get("IMAP_PASS") or os.environ["SMTP_PASS"]
    folder = os.environ.get("IMAP_FOLDER") or "INBOX"
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    out = []
    box = imaplib.IMAP4_SSL(os.environ["IMAP_HOST"], int(os.environ.get("IMAP_PORT") or 993),
                            timeout=60)
    try:
        box.login(user, password)
        status, _ = box.select('"' + folder.replace('"', '\\"') + '"', readonly=True)
        if status != "OK":
            raise RuntimeError(f"Mailbox folder not found: {folder}")
        # IMAP dates are whole days, so ask for one extra and filter precisely below.
        day = (since - dt.timedelta(days=1)).strftime("%d-%b-%Y")
        _, data = box.search(None, "SINCE", day)
        for num in data[0].split():
            _, parts = box.fetch(num, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            item = parse_message(raw) if raw else None
            if item and item["time"] >= since:
                out.append(item)
    finally:
        try:
            box.logout()
        except Exception:
            pass
    return sorted(out, key=lambda m: m["time"], reverse=True)


if __name__ == "__main__":
    if not configured():
        sys.exit("No mailbox configured: set IMAP_HOST, IMAP_USER and IMAP_PASS.")
    for m in fetch_newsletters(14):
        print(f"{m['time']:%Y-%m-%d}  {m['sender'][:28]:28}  {m['title'][:60]:60}  "
              f"{len(m['text']) // 6:>5} words  {'link' if m['url'] else 'no link'}")
