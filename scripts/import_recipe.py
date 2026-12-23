#!/usr/bin/env python3
"""Turn a recipe web page into a markdown file for this cookbook.

Most recipe sites embed the recipe as schema.org "Recipe" data (JSON-LD)
inside the page. This script reads that data, so it doesn't depend on any
site's visual layout. Standard library only: no installs needed.

Usage:
    python scripts/import_recipe.py "https://example.com/some-recipe"
    python scripts/import_recipe.py --html saved_page.html --source-url URL

In GitHub Actions the URL can also come from the ISSUE_TITLE / ISSUE_BODY
environment variables.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from metric import to_metric
from recipe_files import get_field, save_image, set_field, yaml_value

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
MAX_TAGS = 6


class RecipeError(Exception):
    """Raised with a message that is safe to show to the user."""


class FetchError(Exception):
    """One way of downloading a page failed; blocked=True means the site refused us."""

    def __init__(self, message: str, blocked: bool = False, unreachable: bool = False) -> None:
        super().__init__(message)
        self.blocked = blocked
        self.unreachable = unreachable


# --------------------------------------------------------------------------
# Fetching and finding the recipe data
# --------------------------------------------------------------------------

def find_url(*texts: str | None) -> str:
    for text in texts:
        if text:
            match = URL_RE.search(text)
            if match:
                return match.group(0).rstrip(".,;")
    raise RecipeError("I couldn't find a link (starting with http) in the issue.")


# Answers that mean "this site blocks scripts", worth retrying another way.
BLOCKED_CODES = {401, 403, 406, 429, 451, 503}
ARCHIVE_URL = "https://web.archive.org/web/2id_/{url}"  # newest saved copy, unchanged


def _headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en,nb;q=0.8,*;q=0.5",
        "Accept-Encoding": "gzip",
    }


def fetch_direct(url: str) -> str:
    """Plain download with Python's standard library."""
    request = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as err:
        raise FetchError(f"error {err.code}", blocked=err.code in BLOCKED_CODES) from err
    except (urllib.error.URLError, TimeoutError) as err:
        raise FetchError(f"couldn't reach the website ({getattr(err, 'reason', err)})",
                         unreachable=True) from err
    return raw.decode(charset, errors="replace")


def fetch_as_browser(url: str) -> str:
    """Download the way Chrome does, so the connection itself looks like a browser.

    Many sites (often behind Cloudflare) refuse scripts by the shape of the
    connection, not the User-Agent. curl_cffi copies Chrome's; it's optional.
    """
    try:
        from curl_cffi import requests as browser
    except ImportError as err:
        raise FetchError("browser download not installed (pip install curl_cffi)") from err
    try:
        response = browser.get(url, impersonate="chrome", timeout=30)
    except Exception as err:  # curl_cffi raises its own error types
        raise FetchError(f"browser download failed ({err})") from err
    if response.status_code >= 400:
        raise FetchError(f"error {response.status_code}", blocked=response.status_code in BLOCKED_CODES)
    return response.text


ARCHIVE_RETRY_WAITS = (10, 30)  # seconds; the Archive refuses bursts of requests


def fetch_archived(url: str) -> str:
    """The Internet Archive's newest saved copy of the page.

    The Archive turns away quick repeat requests (connection refused, 429),
    so wait and try again a couple of times before giving up.
    """
    for wait in (*ARCHIVE_RETRY_WAITS, None):
        try:
            return fetch_direct(ARCHIVE_URL.format(url=url))
        except FetchError as err:
            if wait is None or not (err.blocked or err.unreachable):
                raise
            print(f"::warning::The Internet Archive said no ({err}); trying again in {wait} s",
                  file=sys.stderr)
            time.sleep(wait)
    raise AssertionError("unreachable")


FETCHERS = [
    ("the website", fetch_direct),
    ("the website as a browser", fetch_as_browser),
    ("the Internet Archive's copy", fetch_archived),
]


def fetch_recipe(url: str) -> tuple[dict, dict]:
    """Download the page and find its recipe, trying the next way when one fails.

    The other ways are only tried when the site blocked us or the page had
    no recipe data (a "checking your browser" page, for instance); a page
    that doesn't exist won't be in the archive either.
    """
    url = url.split("#", 1)[0]
    tried = []
    for name, fetcher in FETCHERS:
        try:
            page = fetcher(url)
            recipe, meta = find_recipe(page)
        except FetchError as err:
            tried.append(f"{name} ({err})")
            print(f"::warning::{name}: {err}", file=sys.stderr)
            if fetcher is fetch_direct and not err.blocked:
                break
            continue
        except RecipeError:
            tried.append(f"{name} (no recipe data on the page)")
            print(f"::warning::{name}: no recipe data on the page", file=sys.stderr)
            continue
        if fetcher is not fetch_direct:
            print(f"Got the recipe from {name}")
        return recipe, meta
    if tried and all(t.endswith("(no recipe data on the page)") for t in tried):
        raise RecipeError(
            "This page doesn't include recipe data that I can read "
            "(no schema.org Recipe found). You can add it by hand instead."
        )
    raise RecipeError(
        "I couldn't download this recipe. I tried "
        + (", ".join(tried[:-1]) + " and " + tried[-1] if len(tried) > 1 else tried[0])
        + ". Some sites block automated downloads; you can add this one by hand instead."
    )


class _JsonLdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self.meta: dict[str, str] = {}
        self._in_jsonld = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and (attrs.get("type") or "").lower() == "application/ld+json":
            self._in_jsonld = True
            self._buffer = []
        elif tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content") and key not in self.meta:
                self.meta[key] = attrs["content"]

    def handle_endtag(self, tag):
        if tag == "script" and self._in_jsonld:
            self.blocks.append("".join(self._buffer))
            self._in_jsonld = False

    def handle_data(self, data):
        if self._in_jsonld:
            self._buffer.append(data)


class _IngredientGroupCollector(HTMLParser):
    """Ingredient headings ("For the marinade") from WP Recipe Maker recipe cards.

    schema.org's recipeIngredient is one flat list, so the headings are only in
    the visible page. Each card becomes a list of [heading, ingredient count].
    """

    def __init__(self) -> None:
        super().__init__()
        self.cards: list[list[list]] = []
        self._name_tag = ""

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if "wprm-recipe-ingredients-container" in classes:
            self.cards.append([])
        elif not self.cards:
            return
        elif "wprm-recipe-ingredient-group" in classes:
            self.cards[-1].append(["", 0])
        elif not self.cards[-1]:
            return
        elif "wprm-recipe-ingredient-group-name" in classes:
            self._name_tag = tag
        elif tag == "li" and "wprm-recipe-ingredient" in classes:
            self.cards[-1][-1][1] += 1

    def handle_endtag(self, tag):
        if tag == self._name_tag:
            self._name_tag = ""

    def handle_data(self, data):
        if self._name_tag:
            self.cards[-1][-1][0] += data


def ingredient_groups(page_html: str, total: int) -> list[tuple[str, int]]:
    """[(heading, number of ingredients)], or [] if the page has no headings.

    Only a card with exactly as many ingredients as the recipe data is used,
    so an ingredient can't end up under the wrong heading.
    """
    collector = _IngredientGroupCollector()
    collector.feed(page_html)
    for card in collector.cards:
        groups = [(clean(name).rstrip(": "), count) for name, count in card if count]
        if sum(count for _, count in groups) == total and any(name for name, _ in groups):
            return groups
    return []


def _is_recipe(node: dict) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(isinstance(k, str) and k.split("/")[-1] == "Recipe" for k in kinds)


def _walk(node):
    """Yield every dict inside a JSON-LD structure (handles @graph and lists)."""
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for value in node.values():
            if isinstance(value, (list, dict)):
                yield from _walk(value)


def find_recipe(page_html: str) -> tuple[dict, dict]:
    collector = _JsonLdCollector()
    collector.feed(page_html)
    for block in collector.blocks:
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            # Some sites put raw newlines inside strings; try once more leniently.
            try:
                data = json.loads(block.strip(), strict=False)
            except json.JSONDecodeError:
                continue
        for node in _walk(data):
            if _is_recipe(node):
                total = len(as_list(node.get("recipeIngredient") or node.get("ingredients")))
                node["ingredientGroups"] = ingredient_groups(page_html, total)
                return node, collector.meta
    raise RecipeError(
        "This page doesn't include recipe data that I can read "
        "(no schema.org Recipe found). You can add it by hand instead."
    )


# --------------------------------------------------------------------------
# Cleaning up the fields
# --------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")


def clean(text) -> str:
    if text is None:
        return ""
    if isinstance(text, dict):
        text = text.get("text") or text.get("name") or ""
    text = str(text)
    for _ in range(2):  # some sites double-encode entities
        text = html.unescape(text)
    text = _TAG_RE.sub(" ", text)
    text = text.replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip()


def tidy_brackets(text: str) -> str:
    """'1 cup poha ((beaten rice )(thick))' -> '1 cup poha (beaten rice, thick)'."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\(\s*\(", "(", text)
        text = re.sub(r"\)\s*\)", ")", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\)\s*\(", ", ", text)
    text = re.sub(r"\s*\(\)", "", text)
    return text.strip()


def as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def first_image(value) -> str:
    for item in as_list(value):
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, dict):
            url = item.get("url") or item.get("contentUrl") or item.get("@id")
            if isinstance(url, str) and url.startswith("http"):
                return url
    return ""


def name_of(value) -> str:
    for item in as_list(value):
        if isinstance(item, str):
            return clean(item)
        if isinstance(item, dict) and item.get("name"):
            return clean(item["name"])
    return ""


_DURATION_RE = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$",
    re.IGNORECASE,
)


def duration(value) -> str:
    """'PT1H30M' -> '1 h 30 min'. Non-ISO text is passed through."""
    text = clean(value)
    if not text:
        return ""
    match = _DURATION_RE.match(text)
    if not match or not any(match.groupdict().values()):
        return text
    parts = {k: float(v or 0) for k, v in match.groupdict().items()}
    minutes = round(parts["d"] * 1440 + parts["h"] * 60 + parts["m"] + parts["s"] / 60)
    if minutes <= 0:
        return ""
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    return f"{hours} h" if hours else f"{mins} min"


def servings(value) -> str:
    options = [clean(v) for v in as_list(value) if clean(v)]
    if not options:
        return ""
    # Prefer a descriptive value ("4 portions") over a bare number ("4").
    for option in options:
        if not option.isdigit():
            return option
    return options[0]


def instructions(value) -> list[tuple[str, list[str]]]:
    """Return [(section title, [steps])]. Untitled steps use title ''."""
    sections: list[tuple[str, list[str]]] = [("", [])]

    def add_step(text: str) -> None:
        if text:
            sections[-1][1].append(text)

    def visit(item) -> None:
        if isinstance(item, str):
            # A single block of text: split into lines/paragraphs.
            raw = html.unescape(item)
            raw = re.sub(r"(?i)<br\s*/?>|</p>|</li>", "\n", raw)
            for line in raw.split("\n"):
                line = re.sub(r"^\s*(\d+[.)]|step \d+:?)\s*", "", clean(line), flags=re.I)
                add_step(line)
        elif isinstance(item, list):
            for sub in item:
                visit(sub)
        elif isinstance(item, dict):
            kinds = as_list(item.get("@type"))
            if "HowToSection" in kinds:
                sections.append((clean(item.get("name")), []))
                visit(item.get("itemListElement") or [])
                sections.append(("", []))
            elif item.get("itemListElement") and not item.get("text"):
                visit(item["itemListElement"])
            else:
                add_step(clean(item.get("text") or item.get("name")))

    visit(value)
    return [(title, steps) for title, steps in sections if steps]


# Tags follow one pattern: course, cuisine, dish, then what's in it
# (chicken, pork, ... or vegetarian). E.g. ["main", "italian", "pasta", "chicken", "pork"].
COURSES = {
    "breakfast": "breakfast", "brunch": "breakfast",
    "main": "main", "main course": "main", "main dish": "main", "mains": "main",
    "dinner": "main", "lunch": "main", "entree": "main",
    "side": "side", "side dish": "side", "sides": "side",
    "appetizer": "appetizer", "appetiser": "appetizer", "starter": "appetizer", "starters": "appetizer",
    "snack": "snack", "snacks": "snack",
    "dessert": "dessert", "desserts": "dessert", "sweet": "sweet", "sweets": "sweet",
    "soup": "soup", "salad": "salad", "drink": "drink", "drinks": "drink", "beverage": "drink",
    "baking": "baking", "bread": "bread",
}
CUISINES = {
    "indian": "indian", "south indian": "indian", "north indian": "indian", "hyderabadi": "indian",
    "maharashtrian": "indian", "punjabi": "indian", "indo chinese": "indian", "indo-chinese": "indian",
    "italian": "italian", "chinese": "chinese", "thai": "thai", "japanese": "japanese",
    "korean": "korean", "vietnamese": "vietnamese", "mexican": "mexican", "french": "french",
    "greek": "greek", "spanish": "spanish", "middle eastern": "middle eastern",
    "lebanese": "middle eastern", "turkish": "turkish", "american": "american",
    "british": "british", "norwegian": "norwegian", "scandinavian": "scandinavian",
}
# Words for the dish itself, looked for in the title and keywords. Order matters: first hit wins.
DISHES = [
    ("biryani", "biryani"), ("poha", "poha"), ("pohe", "poha"), ("lasagna", "lasagna"),
    ("lasagne", "lasagna"), ("pasta", "pasta"), ("spaghetti", "pasta"), ("fettuccine", "pasta"),
    ("penne", "pasta"), ("linguine", "pasta"), ("macaroni", "pasta"), ("risotto", "risotto"),
    ("pizza", "pizza"), ("noodles", "noodles"), ("ramen", "noodles"), ("fried rice", "rice"),
    ("pulao", "rice"), ("curry", "curry"), ("dal", "dal"), ("daal", "dal"), ("soup", "soup"),
    ("salad", "salad"), ("stew", "stew"), ("cake", "cake"), ("cookies", "cookies"),
    ("halwa", "halwa"), ("bread", "bread"), ("tacos", "tacos"), ("chili", "chili"),
]
ITALIAN_DISHES = {"pasta", "lasagna", "risotto", "pizza"}
# What's in it, from the ingredient list. Anything here means the recipe isn't vegetarian.
PROTEINS = [
    ("chicken", r"chicken"),
    ("beef", r"beef|steak|minced meat|ground meat|veal"),
    ("pork", r"pork|bacon|ham|pancetta|prosciutto|chorizo|salami|lard"),
    ("lamb", r"lamb|mutton|goat"),
    ("fish", r"fish|salmon|tuna|cod|haddock|mackerel|trout|sardines?|anchov(?:y|ies)"),
    ("seafood", r"prawns?|shrimps?|crab|lobster|mussels|clams|squid|scallops?"),
]
NON_VEG = r"gelatin|turkey|duck|sausages?|meat"


def _word(pattern: str, text: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", text) is not None


def tags(recipe: dict) -> list[str]:
    def add(tag):
        if tag and tag not in found:
            found.append(tag)

    found: list[str] = []
    title = clean(recipe.get("name")).lower()
    keywords = [k.strip().lower() for item in as_list(recipe.get("keywords")) for k in clean(item).split(",")]
    ingredients = " ".join(clean(i) for i in as_list(recipe.get("recipeIngredient") or recipe.get("ingredients"))).lower()

    # 1. Course: "Dessert / Sweet" -> dessert, sweet; "Dinner" -> main.
    for item in as_list(recipe.get("recipeCategory")):
        for piece in re.split(r"[/,&]| and ", clean(item).lower()):
            add(COURSES.get(piece.strip()))

    # 2. Cuisine. Vague labels like "Western" are skipped; a pasta dish counts as Italian.
    for item in as_list(recipe.get("recipeCuisine")) + keywords:
        piece = clean(item).lower().strip()
        add(CUISINES.get(piece) or next((c for k, c in CUISINES.items() if piece.startswith(k + " ")), None))

    # 3. The kind of dish.
    haystack = " ".join([title] + keywords)
    dish = next((d for word, d in DISHES if _word(word, haystack)), None)
    if dish in ITALIAN_DISHES and not any(t in CUISINES.values() for t in found):
        add("italian")
    add(dish)

    # 4. What's in it: chicken, pork, ... or vegetarian.
    if ingredients:
        # Chicken stock or fish sauce rules out vegetarian, but doesn't make it a chicken or fish dish.
        flavourings = r"\b(\w+) (?:stock|broth|bouillon|sauce|cubes?)\b"
        mains = re.sub(flavourings, "", ingredients + " " + title)
        meats = [name for name, pattern in PROTEINS if _word(pattern, mains)]
        for name in meats:
            add(name)
        meat_flavouring = any(_word(p, " ".join(re.findall(flavourings, ingredients))) for _, p in PROTEINS)
        if not meats and not meat_flavouring and not _word(NON_VEG, ingredients):
            add("vegetarian")
    return found[:MAX_TAGS]


def slugify(text: str) -> str:
    text = re.sub(r"['’`]", "", text.lower())
    for src, dst in (("æ", "ae"), ("ø", "o"), ("å", "a"), ("ß", "ss")):
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60].rstrip("-") or "recipe"


# --------------------------------------------------------------------------
# Writing markdown
# --------------------------------------------------------------------------

def to_markdown(recipe: dict, source_url: str, meta: dict, today: dt.date) -> tuple[str, str]:
    title = clean(recipe.get("name")) or clean(meta.get("og:title")) or "Untitled recipe"
    # "Poha Recipe (Indian Breakfast)" -> "Poha (Indian Breakfast)"
    shorter = re.sub(r"\s+recipe\b", "", title, flags=re.IGNORECASE).strip()
    if shorter and shorter != title and len(shorter.split()) >= 1:
        title = shorter
    front = {
        "title": title,
        "source": source_url,
        "author": name_of(recipe.get("author")),
        "image": first_image(recipe.get("image")) or meta.get("og:image", ""),
        "servings": to_metric(servings(recipe.get("recipeYield"))),
        "prep_time": duration(recipe.get("prepTime")),
        "cook_time": duration(recipe.get("cookTime")),
        "total_time": duration(recipe.get("totalTime")),
        "tags": tags(recipe),
    }

    lines = ["---"]
    for key, value in front.items():
        if value:
            lines.append(f"{key}: {yaml_value(value)}")
    lines.append(f"added: {today.isoformat()}")
    lines.append("tried: false  # change to true once you've made it and liked it")
    lines.append("---")
    header = "\n".join(lines)

    body: list[str] = []
    description = to_metric(clean(recipe.get("description")))
    if description:
        body += [description, ""]

    # Measurements are converted to metric (teaspoons and tablespoons stay).
    ingredients = [to_metric(tidy_brackets(clean(i))) for i in as_list(recipe.get("recipeIngredient") or recipe.get("ingredients"))]
    body += ["## Ingredients", ""]
    if not any(ingredients):
        body += ["- (none listed)", ""]
    start = 0
    for heading, count in recipe.get("ingredientGroups") or [("", len(ingredients))]:
        items = [f"- {i}" for i in ingredients[start:start + count] if i]
        start += count
        if items:
            body += ([f"### {heading}", ""] if heading else []) + items + [""]

    body.append("## Instructions")
    body.append("")
    sections = instructions(recipe.get("recipeInstructions"))
    for title_, steps in sections:
        if title_:
            body += [f"### {title_}", ""]
        body += [f"{n}. {to_metric(step)}" for n, step in enumerate(steps, 1)]
        body.append("")
    if not sections:
        body += ["See the original recipe for the steps.", ""]

    body += ["## Notes", "", "<!-- Add your own notes here, e.g. - Use less salt -->", ""]

    text = "\n".join(body)
    if "{{" in text or "{%" in text:
        # Keep Jekyll from treating recipe text as template code.
        text = "{% raw %}\n" + text.replace("{% endraw %}", "") + "{% endraw %}\n"
    return title, f"{header}\n\n{text.rstrip()}\n"


def unique_path(folder: Path, slug: str) -> Path:
    path = folder / f"{slug}.md"
    n = 2
    while path.exists():
        path = folder / f"{slug}-{n}.md"
        n += 1
    return path


def already_imported(folder: Path, url: str) -> Path | None:
    needle = f"source: {yaml_value(url)}"
    for path in folder.glob("*.md"):
        if needle in path.read_text(encoding="utf-8"):
            return path
    return None


def set_output(**values: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={value.replace(chr(10), ' ')}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", nargs="?", help="recipe page URL")
    parser.add_argument("--html", help="read a saved HTML file instead of downloading")
    parser.add_argument("--source-url", help="URL to record when using --html")
    parser.add_argument("--out", default="_recipes", help="folder for recipe files")
    parser.add_argument("--date", help="date to record (YYYY-MM-DD), default today")
    parser.add_argument("--no-images", action="store_true", help="link photos instead of downloading them")
    args = parser.parse_args(argv)

    try:
        if args.html:
            url = args.source_url or args.url or ""
            page = Path(args.html).read_text(encoding="utf-8")
        else:
            url = find_url(args.url, os.environ.get("ISSUE_TITLE"), os.environ.get("ISSUE_BODY"))
            page = None

        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        if url:
            existing = already_imported(out, url)
            if existing:
                raise RecipeError(f"This recipe is already in the cookbook: `{existing.as_posix()}`")

        if page is None:
            recipe, meta = fetch_recipe(url)
        else:
            recipe, meta = find_recipe(page)
        today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
        title, markdown = to_markdown(recipe, url, meta, today)
        path = unique_path(out, slugify(title))
        from recipe_files import form_fields

        added_by = " ".join(form_fields(os.environ.get("ISSUE_BODY", "")).get("added by", "").split())[:40]
        if added_by:
            markdown = set_field(markdown, "added_by", yaml_value(added_by))
        image = get_field(markdown, "image")
        if image and not args.no_images:
            local = save_image(image, path.stem, referer=url or None)
            if local:
                markdown = set_field(markdown, "image", yaml_value(local))
        path.write_text(markdown, encoding="utf-8")
    except RecipeError as err:
        print(f"::error::{err}", file=sys.stderr)
        set_output(error=str(err))
        return 1

    print(f"Saved '{title}' to {path.as_posix()}")
    set_output(path=path.as_posix(), title=title, slug=path.stem)

    # Started from a wishlist dish? Then it has a recipe now: take it off the list.
    from recipe_files import form_fields
    from wishlist import remove_wish

    wish = form_fields(os.environ.get("ISSUE_BODY", "")).get("wishlist dish", "")
    removed = remove_wish(wish) if wish else None
    if removed:
        print(f"Removed '{removed}' from the wishlist")
        set_output(removed_wish=removed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
