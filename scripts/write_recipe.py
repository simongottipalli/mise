#!/usr/bin/env python3
"""Write a recipe by hand, all at once or a bit at a time.

The "Write a recipe" form opens an issue titled "Write recipe: …"
(ISSUE_BODY environment variable):

    ### Recipe            slug of the draft to continue (empty for a new recipe)
    ### Title
    ### Servings          (optional)
    ### Total time        (optional)
    ### Tags              comma separated (optional)
    ### Description       a line or two above the ingredients (optional)
    ### Ingredients       one per line; a line ending in ":" starts a group
    ### Instructions      one step per line; a line ending in ":" starts a section
    ### Notes             (optional)
    ### Status            "Draft …" or "Finished"
    ### Added by          (optional)

A draft is an ordinary recipe with `draft: true` in its front matter: it shows
on the site with a "Draft" label until it's saved as finished.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from import_recipe import slugify
from metric import to_metric
from recipe_files import form_fields, get_field, set_field, split_front, yaml_value

RECIPES = Path("_recipes")
TIMEZONE = ZoneInfo(os.environ.get("COOKBOOK_TZ", "Europe/Oslo"))
MAX_TAGS = 8
SECTIONS = ("Ingredients", "Instructions", "Notes")


class WriteError(Exception):
    pass


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _lines(value: str) -> list[str]:
    # A line starting with "#" would turn into a heading: keep just the text.
    return [re.sub(r"^#+\s*", "", line).strip() for line in value.splitlines() if line.strip()]


def _list(value: str, numbered: bool) -> str:
    out = []
    for line in _lines(value):
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line)
        if line.endswith(":") and len(line) < 60:
            out += ["", f"### {line[:-1].strip()}", ""]
        else:
            out.append(f"{'1.' if numbered else '-'} {to_metric(line)}")
    return "\n".join(out).strip()


def _sections(body: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a recipe body into (intro, [(heading, text), ...])."""
    parts = re.split(r"^## +(.+?)\s*$", body, flags=re.MULTILINE)
    return parts[0].strip(), [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def _remove_field(text: str, key: str) -> str:
    front, rest = split_front(text)
    front = re.sub(rf"^{re.escape(key)}:.*\n?", "", front + "\n", flags=re.MULTILINE).rstrip("\n")
    return f"---\n{front}\n---\n{rest}"


def write(body: str, today: dt.date) -> tuple[Path, str, bool, bool]:
    """Create or update a recipe. Returns (path, title, is_draft, is_new)."""
    fields = form_fields(body)
    title = _one_line(fields.get("title", ""))[:120]
    if not title:
        raise WriteError("The recipe needs a name.")
    draft = not fields.get("status", "").strip().lower().startswith("finish")
    ingredients = _list(fields.get("ingredients", ""), numbered=False)
    instructions = _list(fields.get("instructions", ""), numbered=True)
    if not draft and not (ingredients and instructions):
        raise WriteError("To finish the recipe it needs both ingredients and steps. "
                         "You can save it as a draft for now.")

    slug = fields.get("recipe", "").strip().lower()
    if slug:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", slug) or not (RECIPES / f"{slug}.md").exists():
            raise WriteError("I couldn't find that draft any more. Maybe it was renamed or deleted?")
        path = RECIPES / f"{slug}.md"
        text = path.read_text(encoding="utf-8")
        is_new = False
    else:
        path = RECIPES / f"{slugify(title)}.md"
        if path.exists():
            existing = get_field(path.read_text(encoding="utf-8"), "title") or title
            raise WriteError(f"There's already a recipe called **{existing}**. Pick another name, "
                             "or open that recipe to continue it.")
        added_by = _one_line(fields.get("added by", ""))[:40]
        text = "---\n" + (f"added_by: {yaml_value(added_by)}\n" if added_by else "") + \
               f"added: {today.isoformat()}\n---\n"
        is_new = True

    # Front matter: what the form shows is replaced, everything else (photo, cook log…) is kept.
    text = set_field(text, "title", yaml_value(title))
    tags = []
    for tag in fields.get("tags", "").split(","):
        tag = _one_line(tag).lower().lstrip("#")
        if tag and tag not in tags:
            tags.append(tag)
    for key, value in (("servings", to_metric(_one_line(fields.get("servings", "")))[:60]),
                       ("total_time", _one_line(fields.get("total time", ""))[:60]),
                       ("tags", tags[:MAX_TAGS])):
        text = set_field(text, key, yaml_value(value)) if value else _remove_field(text, key)
    text = set_field(text, "draft", "true") if draft else _remove_field(text, "draft")

    # Body: intro and the three form sections are replaced, any other sections are kept.
    front, rest = split_front(text)
    _, old_sections = _sections(rest)
    new = {"Ingredients": ingredients, "Instructions": instructions,
           "Notes": "\n".join(to_metric(line.rstrip()) for line in fields.get("notes", "").strip().splitlines())}
    others = [(h, t) for h, t in old_sections if h not in SECTIONS]
    parts = []
    description = fields.get("description", "").strip()
    if description:
        parts.append(description)
    for heading in SECTIONS:
        if new[heading] or heading == "Notes":  # an empty Notes heading is hidden by the site
            parts.append(f"## {heading}\n\n{new[heading]}".rstrip())
    parts += [f"## {h}\n\n{t}".rstrip() for h, t in others]
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"---\n{front}\n---\n\n" + "\n\n".join(parts) + "\n", encoding="utf-8")
    return path, title, draft, is_new


def main() -> int:
    today = dt.datetime.now(TIMEZONE).date()
    try:
        path, title, draft, is_new = write(os.environ.get("ISSUE_BODY", ""), today)
    except WriteError as err:
        print(f"::error::{err}", file=sys.stderr)
        _output(error=str(err))
        return 1
    if draft:
        message = f"📝 Saved **{title}** as a draft. Finish it whenever you like."
    else:
        message = f"✅ {'Added' if is_new else 'Finished'} **{title}**."
    print(message)
    _output(path=path.as_posix(), slug=path.stem, title=title, message=message)
    return 0


def _output(**values: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={value.replace(chr(10), ' ')}\n")


if __name__ == "__main__":
    sys.exit(main())
