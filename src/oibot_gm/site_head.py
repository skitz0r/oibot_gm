"""THE head tags every public page shares: the site's name, its icon links and the link-preview (Open Graph) tags.

The icon files live in web/static/site/ and are served at the root (/favicon.svg, /favicon.ico, /apple-touch-icon.png)
by web/app.py. Every page head (the guide, the boss notes, the PAGE_HEAD pages, the sign-in pages, the SPA's
index.html) carries ICON_LINKS so a tab, a bookmark and a phone's home screen show the site's mark. A page someone
shares (the guide, the guild homepage, a public schedule) also carries og() so Discord and other chats show a title
and a line under the link. No web imports here: boss_guide and boss_notes build their own heads."""

from __future__ import annotations

import html
from pathlib import Path

SITE_NAME = "Early and Often"
THEME_COLOR = "#14171A"  # the site bar's black: a phone's browser chrome matches it
ICON_DIR = Path(__file__).resolve().parent / "web" / "static" / "site"
ICON_FILES = {"favicon.svg": "image/svg+xml", "favicon.ico": "image/x-icon", "apple-touch-icon.png": "image/png", "og.png": "image/png"}
OG_IMAGE = "/og.png"  # the 1200x630 banner a link preview shows (web/static/site/og.png)
SUMMARY_CARD = '<meta name="twitter:card" content="summary">'
ICON_LINKS = ('<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">'
              f'<link rel="apple-touch-icon" href="/apple-touch-icon.png"><meta name="theme-color" content="{THEME_COLOR}">')


def titled(what: str | None) -> str:
    """A page's <title> text: 'Raid guide · Early and Often', or the site's name alone."""
    return f"{what} · {SITE_NAME}" if what and what != SITE_NAME else SITE_NAME


def og(title: str, desc: str | None = None) -> str:
    """The link-preview tags for a page people share. Plain text in, escaped here."""
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    out = (f'<meta property="og:type" content="website"><meta property="og:site_name" content="{e(SITE_NAME)}">'
           f'<meta property="og:title" content="{e(title)}">{SUMMARY_CARD}')
    if desc:
        out += f'<meta property="og:description" content="{e(desc)}">'
    return out


def og_image(origin: str) -> str:
    """The tags that put the banner on a preview, for a page served at `origin` (a full https address)."""
    url = html.escape(origin.rstrip("/") + OG_IMAGE, quote=True)
    return (f'<meta name="twitter:card" content="summary_large_image"><meta property="og:image" content="{url}">'
            '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">')
