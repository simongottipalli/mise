#!/usr/bin/env python3
"""Record that a recipe was cooked: sets `last_made`, counts `times_made`,
and optionally gives it the "Tried & approved" seal.

Reads the "I made this" issue form from the ISSUE_BODY environment variable:

    ### Recipe
    kanda-poha
    ### When did you make it?
    _No response_            (empty = today)
    ### Verdict
    - [X] Tried & approved ...
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from recipe_files import get_field, set_field

RECIPES = Path("_recipes")
TIMEZONE = ZoneInfo(os.environ.get("COOKBOOK_TZ", "Europe/Oslo"))


class LogError(Exception):
    pass


def form_fields(body: str) -> dict[str, str]:
    """Turn '### Heading\\n\\nvalue' sections of an issue form into a dict."""
    fields: dict[str, str] = {}
    for match in re.finditer(r"^###\s+(.+?)\s*\n(.*?)(?=^###\s|\Z)", body or "", re.MULTILINE | re.DOTALL):
        value = match.group(2).strip()
        fields[match.group(1).strip().lower()] = "" if value == "_No response_" else value
    return fields


def find_recipe(name: str) -> Path:
    name = name.strip().strip("/").removesuffix(".md")
    name = name.split("/")[-1]  # accepts "kanda-poha", "_recipes/kanda-poha.md" or a page URL
    path = RECIPES / f"{name}.md"
    if path.exists():
        return path
    for candidate in RECIPES.glob("*.md"):  # fall back to matching the title
        if (get_field(candidate.read_text(encoding="utf-8"), "title") or "").lower() == name.lower():
            return candidate
    raise LogError(f"I couldn't find a recipe called `{name}`.")


def parse_date(text: str, today: dt.date) -> dt.date:
    text = text.strip()
    if not text or text.lower() in ("today", "i dag"):
        return today
    if text.lower() in ("yesterday", "i går"):
        return today - dt.timedelta(days=1)
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%d.%m.%y", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise LogError(f"I didn't understand the date `{text}`. Use a format like 2026-12-03.")


def log(body: str, today: dt.date) -> tuple[Path, str, str]:
    fields = form_fields(body)
    recipe_name = fields.get("recipe", "")
    if not recipe_name:
        raise LogError("The issue doesn't say which recipe you made.")
    path = find_recipe(recipe_name)
    when = parse_date(fields.get("when did you make it?", ""), today)
    if when > today:
        raise LogError(f"{when.isoformat()} is in the future.")
    approved = bool(re.search(r"-\s*\[[xX]\]", fields.get("verdict", "")))

    text = path.read_text(encoding="utf-8")
    previous = get_field(text, "last_made")
    previous = dt.date.fromisoformat(str(previous)) if previous else None
    if previous is None or when > previous:
        text = set_field(text, "last_made", when.isoformat())
    count = get_field(text, "times_made")
    count = int(count) + 1 if str(count or "").isdigit() else 1
    text = set_field(text, "times_made", str(count))
    if approved:
        text = set_field(text, "tried", "true")
    path.write_text(text, encoding="utf-8")

    title = get_field(text, "title") or path.stem
    times = "first time" if count == 1 else f"{count} times so far"
    summary = f"Logged **{title}** as made on {when.strftime('%-d %b %Y')} ({times})."
    if approved:
        summary += " It now has the ✓ Tried & approved seal."
    return path, title, summary


def main() -> int:
    today = dt.datetime.now(TIMEZONE).date()
    try:
        path, title, summary = log(os.environ.get("ISSUE_BODY", ""), today)
    except LogError as err:
        print(f"::error::{err}", file=sys.stderr)
        _output(error=str(err))
        return 1
    print(summary)
    _output(path=path.as_posix(), slug=path.stem, title=title, summary=summary)
    return 0


def _output(**values: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={value.replace(chr(10), ' ')}\n")


if __name__ == "__main__":
    sys.exit(main())
