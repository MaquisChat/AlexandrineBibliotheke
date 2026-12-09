# Reading Desk

One list of magazines, journals and newsletters (`sources.yaml`), and four things built from it:

| What | Where it shows up | Built by |
|---|---|---|
| Import files for a feed reader app | iPhone, iPad, web | `scripts/build_opml.py` |
| Digest page of everything new | Any browser; add to the iOS home screen | `digest.yml`, three times a day |
| Weekly EPUB and whole magazine issues | PocketBook Verse | `weekly-verse.yml`, Fridays |
| Single article on demand | PocketBook Verse | `push-article.yml` |

The scheduled parts run on GitHub Actions, so nothing needs to stay switched on at home.

## 1. Reader app on iPhone and iPad

Run `python scripts/build_opml.py` and import one of the files it writes to `out/`:

- `reading-desk-tier1.opml`: the 63 most influential sources. Start here.
- `reading-desk.opml`: all 131 sources with a feed, in folders by category.

Apps that import these files and sync between iPhone and iPad:

- **NetNewsWire**: free, syncs through iCloud. No inbox for email newsletters.
- **Feedbin** or **Readwise Reader**: paid, and each gives you an email address.
  Point paid Substack subscriptions at that address and the full posts arrive
  in the same app as the feeds. (A Substack's public feed carries only previews
  of paid posts.)

Eighteen publications have no working feed (`feed: null` in `sources.yaml`);
follow those through their email newsletters.

## 2. Cloud job setup

1. Create a GitHub repository and push this folder to its `main` branch.
2. Settings → Pages → Source: **GitHub Actions**. The digest page appears at
   `https://<you>.github.io/<repo>/`. On a free GitHub plan the repository must
   be public for Pages, which makes the page (headlines only) public too.
3. On the PocketBook, find its Send-to-PocketBook address (Settings → Accounts
   and synchronisation). The first email from a new sender must be confirmed
   once from a link PocketBook emails you.
4. Settings → Secrets and variables → Actions, add:

   | Secret | Value |
   |---|---|
   | `VERSE_EMAIL` | the device's `...@pbsync.com` address |
   | `SMTP_HOST`, `SMTP_PORT` | your mail provider's sending server, e.g. `smtp.gmail.com`, `587` |
   | `SMTP_USER`, `SMTP_PASS` | the sending account and an app password for it |
   | `CALIBRE_LOGINS` | optional, JSON of magazine logins (see `calibre.yaml`) |

5. Actions tab → run **Digest page** and **Weekly PocketBook delivery** once by hand to check them.

## 3. iOS home screen

Open the digest page in Safari → Share → **Add to Home Screen**. It opens full
screen like an app, with filters for academia, tech and public life, tier 1,
unread, category and search. Read state is kept per device.

## 4. Sending single articles to the PocketBook

Create a fine-grained GitHub token limited to this repository with **Actions:
read and write**. Then either or both:

- **Digest page**: tap the gear, enter `owner/repo` and the token. A "Verse"
  button appears beside every article.
- **Share sheet**, from any app: in Shortcuts, make a shortcut that is shown in
  the share sheet and accepts URLs, with one action, *Get Contents of URL*:
  - URL: `https://api.github.com/repos/OWNER/REPO/actions/workflows/push-article.yml/dispatches`
  - Method: POST
  - Headers: `Authorization: Bearer TOKEN`, `Accept: application/vnd.github+json`
  - Request body (JSON): `ref` = `main`; `inputs` = dictionary with `url` = Shortcut Input

The article reaches the device a minute or two later, on its next Wi-Fi sync.
The job fetches pages without logging in, so paywalled articles are refused
rather than sent as a stub.

## Changing what you follow

Edit `sources.yaml`. `tier` sets 1 (read closely) or 2 (skim); `verse: true`
puts a source in the weekly EPUB (only useful where `full_text` is true).
`calibre.yaml` lists the whole-issue magazines. `python scripts/check_feeds.py`
re-tests every feed.

## Running locally

```bash
pip install -r requirements.txt
python scripts/build_digest.py      # site/index.html
python scripts/build_epub.py        # out/reading-desk-<date>.epub
python scripts/push_article.py URL  # out/<title>.epub
```
