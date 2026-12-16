"""Fetch the site's web fonts from Google Fonts once, into src/oibot_gm/web/static/fonts/, so pages never call Google
(production-readiness audit, 2026-12-14). Latin and Latin Extended only. Writes the files and fonts.css (the
@font-face rules, pointing at /fonts/<file>). Run by hand when a family or weight changes; the output is committed.
All families are under the SIL Open Font License 1.1 (OFL.txt beside them)."""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import httpx

FAMILIES = ("Manrope:wght@500;600;700;800", "Source+Sans+3:wght@400;500;600", "JetBrains+Mono:wght@500",
            "Barlow+Condensed:wght@600;700", "Barlow:wght@400;500;600", "IBM+Plex+Mono:wght@400;500")
KEEP = ("latin", "latin-ext")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
OUT = Path(__file__).resolve().parents[1] / "src" / "oibot_gm" / "web" / "static" / "fonts"


def main() -> int:
    url = "https://fonts.googleapis.com/css2?" + "&".join(f"family={f}" for f in FAMILIES) + "&display=swap"
    css = httpx.get(url, headers={"User-Agent": UA}, timeout=30).text
    OUT.mkdir(parents=True, exist_ok=True)
    rules, got = [], {}
    for subset, body in re.findall(r"/\* ([a-z-]+) \*/\s*(@font-face \{.*?\})", css, re.S):
        if subset not in KEEP:
            continue
        src = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.woff2)\)", body).group(1)
        if src not in got:
            data = httpx.get(src, timeout=30).content
            fam = re.search(r"font-family: '([^']+)'", body).group(1).replace(" ", "")
            name = f"{fam}-{subset}-{hashlib.sha256(data).hexdigest()[:8]}.woff2"
            (OUT / name).write_bytes(data)
            got[src] = name
        rules.append(f"/* {subset} */\n" + body.replace(src, f"/fonts/{got[src]}"))
    (OUT / "fonts.css").write_text("\n".join(rules) + "\n")
    print(f"{len(rules)} rules, {len(got)} files in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
