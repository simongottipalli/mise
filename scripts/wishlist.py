#!/usr/bin/env python3
"""Wishlist: dishes to try that don't have a recipe yet.

Each dish is a small file in `_wishlist/`. This script adds one from the
"Add to wishlist" issue form (ISSUE_BODY environment variable):

    ### Dish
    Butter chicken
    ### Notes
    Had it at ...            (optional)
    ### Inspiration link
    https://...              (optional)

`remove_wish()` is used by the recipe importer when a recipe is found for a dish.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from import_recipe import URL_RE, slugify
from recipe_files import form_fields, get_field, yaml_value

WISHLIST = Path("_wishlist")
TIMEZONE = ZoneInfo(os.environ.get("COOKBOOK_TZ", "Europe/Oslo"))


class WishError(Exception):
    pass


def add_wish(body: str, today: dt.date) -> tuple[Path, str]:
    fields = form_fields(body)
    dish = " ".join(fields.get("dish", "").split())
    if not dish:
        raise WishError("The issue doesn't say which dish you want to try.")
    note = fields.get("notes", "").strip()
    link_match = URL_RE.search(fields.get("inspiration link", ""))
    link = link_match.group(0) if link_match else ""

    WISHLIST.mkdir(exist_ok=True)
    path = WISHLIST / f"{slugify(dish)}.md"
    if path.exists():
        raise WishError(f"**{dish}** is already on your wishlist.")
    recipe = Path("_recipes") / f"{slugify(dish)}.md"
    if recipe.exists():
        raise WishError(f"You already have a recipe for **{dish}** in the cookbook.")

    lines = ["---", f"dish: {yaml_value(dish)}"]
    if link:
        lines.append(f"link: {yaml_value(link)}")
    added_by = " ".join(fields.get("added by", "").split())[:40]
    if added_by:
        lines.append(f"added_by: {yaml_value(added_by)}")
    lines += [f"added: {today.isoformat()}", "---", ""]
    if note:
        lines += [note, ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path, dish


def remove_wish(wish_id: str) -> str | None:
    """Delete a wishlist entry; returns the dish name, or None if not found."""
    wish_id = slugify(wish_id.strip().split("/")[-1].removesuffix(".md")) if wish_id.strip() else ""
    path = WISHLIST / f"{wish_id}.md"
    if not wish_id or not path.exists():
        return None
    dish = get_field(path.read_text(encoding="utf-8"), "dish") or wish_id
    path.unlink()
    return dish


def main() -> int:
    today = dt.datetime.now(TIMEZONE).date()
    body = os.environ.get("ISSUE_BODY", "")
    try:
        if os.environ.get("ISSUE_TITLE", "").startswith("Remove wish"):
            wish_id = form_fields(body).get("wishlist dish", "")
            dish = remove_wish(wish_id)
            if not dish:
                raise WishError("That dish isn't on the wishlist any more.")
            message = f"🗑️ Took **{dish}** off your wishlist."
            path = WISHLIST / f"{wish_id}.md"
        else:
            path, dish = add_wish(body, today)
            message = f"⭐ Added **{dish}** to your wishlist."
    except WishError as err:
        print(f"::error::{err}", file=sys.stderr)
        _output(error=str(err))
        return 1
    print(message)
    _output(path=path.as_posix(), dish=dish, message=message)
    return 0


def _output(**values: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={value.replace(chr(10), ' ')}\n")


if __name__ == "__main__":
    sys.exit(main())
