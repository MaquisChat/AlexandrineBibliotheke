"""Build EPUB files, clean article HTML for e-ink, and email files to the PocketBook."""
import datetime as dt
import html
import os
import re
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urljoin

from ebooklib import epub
from lxml import html as lhtml
from lxml_html_clean import Cleaner

CSS = """
body { font-family: serif; line-height: 1.45; }
h1 { font-size: 1.5em; line-height: 1.2; margin: 0 0 .3em; }
h2 { font-size: 1.2em; margin-top: 1.4em; }
p.meta { font-size: .85em; color: #555; margin: 0 0 1.5em; }
blockquote { margin: 1em 1.2em; font-style: italic; }
pre, code { font-size: .85em; white-space: pre-wrap; }
"""

_cleaner = Cleaner(
    scripts=True, javascript=True, comments=True, style=True, inline_style=True,
    links=True, meta=True, page_structure=True, processing_instructions=True,
    embedded=True, frames=True, forms=True, annoying_tags=True,
    remove_tags=["img", "picture", "figure", "svg", "source", "span", "div", "font",
                 "section", "article", "main", "header", "footer", "nav", "aside",
                 "details", "summary"],
    kill_tags=["figcaption", "button", "noscript", "video", "audio", "iframe"],
    safe_attrs_only=True, safe_attrs={"href"},
)


def clean_html(fragment, base_url=""):
    """Reduce article HTML to text markup that every e-reader renders well."""
    if not fragment or not fragment.strip():
        return ""
    try:
        tree = lhtml.fragment_fromstring(fragment, create_parent="div")
        tree = _cleaner.clean_html(tree)
        # Links must be absolute web addresses; in-page and relative ones break in an EPUB.
        for a in tree.iter("a"):
            href = urljoin(base_url, a.get("href") or "") if base_url else (a.get("href") or "")
            if href.startswith(("http://", "https://")):
                a.set("href", href)
            else:
                a.attrib.pop("href", None)
        out = lhtml.tostring(tree, encoding="unicode", method="xml")
    except Exception:
        return "<p>" + html.escape(re.sub(r"<[^>]+>", " ", fragment)) + "</p>"
    out = re.sub(r"^<div>|</div>$", "", out.strip())
    return re.sub(r"<p>\s*(&#160;| )?\s*</p>", "", out)


def make_epub(title, sections, path, author="Reading Desk"):
    """sections: list of (section_title, [article dicts]) with keys
    title, source, author, date, url, html."""
    book = epub.EpubBook()
    book.set_identifier(str(uuid.uuid4()))
    book.set_title(title)
    book.set_language("en")
    book.add_author(author)
    css = epub.EpubItem(uid="css", file_name="style.css", media_type="text/css", content=CSS)
    book.add_item(css)

    toc, spine, n = [], ["nav"], 0
    for section_title, articles in sections:
        chapters = []
        for a in articles:
            n += 1
            ch = epub.EpubHtml(title=a["title"], file_name=f"a{n:03d}.xhtml", lang="en")
            meta = " · ".join(x for x in (a.get("source"), a.get("author"), a.get("date")) if x)
            link = f' · <a href="{html.escape(a["url"], quote=True)}">original</a>' if a.get("url") else ""
            ch.content = (f"<h1>{html.escape(a['title'])}</h1>"
                          f'<p class="meta">{html.escape(meta)}{link}</p>{a["html"]}')
            ch.add_item(css)
            book.add_item(ch)
            chapters.append(ch)
            spine.append(ch)
        if not chapters:
            continue
        if section_title:
            toc.append((epub.Section(section_title, href=chapters[0].file_name), chapters))
        else:
            toc.extend(chapters)
    book.toc = toc
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = spine
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(path), book)
    return n


def send_files(paths, subject="Reading Desk"):
    """Email files to the PocketBook's Send-to-PocketBook address.

    Reads SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS and VERSE_EMAIL from the
    environment. Returns False (and sends nothing) if they are not all set.
    """
    need = ["SMTP_HOST", "SMTP_USER", "SMTP_PASS", "VERSE_EMAIL"]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        print("Not sending: missing " + ", ".join(missing))
        return False
    port = int(os.environ.get("SMTP_PORT") or 587)
    sender = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    for p in paths:
        p = Path(p)
        msg = EmailMessage()
        msg["From"], msg["To"] = sender, os.environ["VERSE_EMAIL"]
        msg["Subject"] = f"{subject}: {p.stem}"
        msg.set_content(f"{p.name}, sent {dt.date.today().isoformat()} by Reading Desk.")
        msg.add_attachment(p.read_bytes(), maintype="application", subtype="epub+zip",
                           filename=p.name)
        ctx = ssl.create_default_context()
        if port == 465:
            server = smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ctx, timeout=60)
        else:
            server = smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=60)
            server.starttls(context=ctx)
        with server:
            server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
            server.send_message(msg)
        print(f"Sent {p.name} ({p.stat().st_size // 1024} KB)")
    return True
