#!/usr/bin/env python3
"""Find a free photo for recipes written by hand that don't have one.

Runs before every site build. For each recipe with no `image` and no
`source` (so it wasn't imported from a website), it searches Wikimedia
Commons for a photo of the dish. Commons only hosts freely licensed files;
on top of that only these are used:

- public domain, CC0, CC BY or CC BY-SA licences (no "non-commercial",
  "no derivatives" or fair-use files),
- files with no extra restrictions (Commons marks trademarks, logos,
  identifiable people, etc. as "restrictions": those are skipped),
- photos whose name doesn't suggest a brand, logo, label or packaging,
- photos that Commons describes as food (so "Sambar" can't be a sambar deer).

The photo is saved into the repo, and the author, licence and a link back are
saved in the recipe (`image_credit`, `image_license`, `image_license_url`,
`image_source`) and shown under the photo, as the licences require.

Put `find_photo: false` in a recipe to never look one up for it.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from recipe_files import get_field, save_image, set_field, yaml_value

RECIPES = Path("_recipes")
API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks automated clients for a descriptive User-Agent.
# Wikimedia's robot policy wants bots to say they're bots (a browser User-Agent gets HTTP 429).
USER_AGENT = "MiseCookbook/1.0 (recipe photo finder; self-hosted family cookbook) python-urllib"
MIN_WIDTH = 800
MAX_PER_RUN = 10  # keep each build quick; the rest are picked up next time

# Licences that allow reuse anywhere, commercial or not, with changes.
_FREE = re.compile(r"^(public domain|pd\b|cc0|cc[ -]by(-sa)?( \d(\.\d)?)?\b)", re.IGNORECASE)
_NOT_FREE = re.compile(r"\b(nc|nd|non-?commercial|no ?deriv|fair use|non-?free)\b", re.IGNORECASE)
# Words in a file name that suggest a brand, trademark or something that isn't the dish itself.
_AVOID = re.compile(
    r"\b(logo|brand|trademark|label|packag\w*|package|box|carton|wrapper|advert\w*|ad|poster|"
    r"menu|sign|signage|billboard|restaurant|store|shop|supermarket|mcdonald\w*|kfc|"
    r"burger king|taco bell|domino\w*|pizza hut|subway|starbucks|nestl[eé]|heinz|kraft|"
    r"barilla|knorr|maggi|old el paso|frozen|ready meal|recipe card|screenshot|"
    r"drawing|illustration|icon|map|diagram|cartoon|painting)\b",
    re.IGNORECASE,
)
_STOP = {"a", "an", "and", "the", "with", "of", "in", "on", "for", "style", "my", "mom's",
         "moms", "grandma's", "grandmas", "easy", "best", "quick", "homemade", "home", "made",
         "restaurant", "crispy", "simple", "classic", "recipe"}
# The photo must be described as food: its categories or description need one of these.
_FOOD = re.compile(
    r"\b(foods?|dish(es)?|cuisine|meals?|cooking|cooked|recipes?|soups?|curr(y|ies)|stews?|"
    r"pasta|noodles?|rice|breads?|desserts?|sweets?|snacks?|breakfast|lunch|dinner|salads?|"
    r"sauces?|baked|fried|grilled|wraps?|sandwich(es)?|street food|vegetarian)\b",
    re.IGNORECASE,
)
_MIMES = {"image/jpeg", "image/png", "image/webp"}


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 1]


def _plain(value: str) -> str:
    """Commons metadata is HTML: keep the text."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def search_terms(title: str) -> list[str]:
    """Queries to try, most specific first: the full name, then without extras."""
    plain = re.sub(r"\(.*?\)", " ", title)              # "Bhindi Fry (Okra Stir Fry)"
    terms = [" ".join(_words(title)), " ".join(_words(plain))]
    for part in re.split(r"\s[-–—|/]\s|:", plain):       # "Dadpe Pohe – Maharashtrian"
        terms.append(" ".join(_words(part)))
    out = []
    for term in terms:
        if term and term not in out:
            out.append(term)
    return out


def _api(params: dict) -> dict:
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def candidates(term: str) -> list[dict]:
    data = _api({
        "action": "query", "generator": "search", "gsrnamespace": "6",
        "gsrsearch": f"{term} filetype:bitmap", "gsrlimit": "20",
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1200", "iiextmetadatalanguage": "en",
    })
    pages = data.get("query", {}).get("pages", [])
    return sorted(pages, key=lambda p: p.get("index", 0))


def pick(pages: list[dict], term: str) -> dict | None:
    """The first search result that is safe to use and really shows the dish."""
    wanted = set(term.split())
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = {k: (v or {}).get("value", "") for k, v in (info.get("extmetadata") or {}).items()}
        name = page.get("title", "")
        about = " ".join([name, _plain(meta.get("ObjectName", "")),
                          _plain(meta.get("ImageDescription", "")), meta.get("Categories", "")])
        licence = _plain(meta.get("LicenseShortName", ""))
        if info.get("mime") not in _MIMES or info.get("width", 0) < MIN_WIDTH:
            continue
        if not _FREE.match(licence) or _NOT_FREE.search(licence) or meta.get("NonFree"):
            continue
        if _plain(meta.get("Restrictions", "")):            # trademarked, personality rights…
            continue
        if _AVOID.search(name) or _AVOID.search(_plain(meta.get("ObjectName", ""))):
            continue
        if not wanted <= set(_words(about)):                  # every word of the dish must appear
            continue
        if not _FOOD.search(about):                           # and it must be food
            continue
        author = _plain(meta.get("Artist", "")) or "Unknown author"
        return {
            "url": info.get("thumburl") or info["url"],
            "credit": author[:120],
            "license": licence,
            "license_url": meta.get("LicenseUrl", ""),
            "source": info.get("descriptionurl", ""),
        }
    return None


def find(title: str) -> dict | None:
    for term in search_terms(title):
        try:
            time.sleep(1)  # be gentle with Wikimedia
            choice = pick(candidates(term), term)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as err:
            print(f"::warning::Couldn't search for a photo of {title}: {err}", file=sys.stderr)
            return None
        if choice:
            return choice
    return None


def needs_photo(text: str) -> bool:
    return not get_field(text, "image") and not get_field(text, "source") \
        and get_field(text, "find_photo") is not False and bool(get_field(text, "title"))


def add_photo(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    if not needs_photo(text):
        return False
    title = get_field(text, "title")
    choice = find(str(title))
    if not choice:
        print(f"{path.name}: no free photo found for {title}")
        return False
    local = save_image(choice["url"], path.stem, user_agent=USER_AGENT)
    if not local:
        return False
    text = set_field(text, "image", yaml_value(local))
    for key in ("credit", "license", "license_url", "source"):
        if choice[key]:
            text = set_field(text, f"image_{key}", yaml_value(choice[key]))
    path.write_text(text, encoding="utf-8")
    print(f"{path.name}: added photo by {choice['credit']} ({choice['license']}) from {choice['source']}")
    return True


def main() -> int:
    if not RECIPES.exists():
        return 0
    added = 0
    for path in sorted(RECIPES.glob("*.md")):
        if added >= MAX_PER_RUN:
            break
        added += add_photo(path)
    print(f"{added} photo(s) found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
