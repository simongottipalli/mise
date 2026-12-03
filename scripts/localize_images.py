#!/usr/bin/env python3
"""Download photos that recipes still link to on other websites into the repo.

Runs before every site build, so a recipe added by hand with an
`image: "https://..."` line gets its own copy too. If a recipe points to a
photo file that is missing, the photo is fetched again from the recipe's
original page. Prints what it changed.
"""

from __future__ import annotations

import sys
from pathlib import Path

from recipe_files import get_field, save_image, set_field, yaml_value


def photo_from_source(source: str) -> str | None:
    """Find the photo URL on the original recipe page."""
    from import_recipe import RecipeError, fetch, find_recipe, first_image

    try:
        recipe, meta = find_recipe(fetch(source))
    except RecipeError as err:
        print(f"::warning::Couldn't re-read {source}: {err}", file=sys.stderr)
        return None
    return first_image(recipe.get("image")) or meta.get("og:image") or None


def main() -> int:
    saved: dict[str, str] = {}  # same photo used by several recipes: download once
    changed = 0
    for path in sorted(Path("_recipes").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        try:
            image = get_field(text, "image")
        except ValueError:
            continue
        if not isinstance(image, str):
            continue
        source = get_field(text, "source")
        stem = path.stem
        if not image.startswith(("http://", "https://")):
            if Path(image.lstrip("/")).exists() or not source:
                continue
            # Points to a photo file that isn't in the repo: fetch it again.
            missing = Path(image.lstrip("/"))
            print(f"{path.name}: photo {image} is missing, fetching it from the original page")
            image = photo_from_source(source)
            if not image:
                continue
            stem = missing.stem
        local = saved.get(image) or save_image(image, stem, referer=source)
        if not local:
            continue
        saved[image] = local
        path.write_text(set_field(text, "image", yaml_value(local)), encoding="utf-8")
        print(f"{path.name}: saved photo as {local}")
        changed += 1
    print(f"{changed} recipe photo(s) saved locally.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
