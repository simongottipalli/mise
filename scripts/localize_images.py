#!/usr/bin/env python3
"""Download photos that recipes still link to on other websites into the repo.

Runs before every site build, so a recipe added by hand with an
`image: "https://..."` line gets its own copy too. Prints what it changed.
"""

from __future__ import annotations

import sys
from pathlib import Path

from recipe_files import get_field, save_image, set_field, yaml_value


def main() -> int:
    saved: dict[str, str] = {}  # same photo used by several recipes: download once
    changed = 0
    for path in sorted(Path("_recipes").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        try:
            image = get_field(text, "image")
        except ValueError:
            continue
        if not isinstance(image, str) or not image.startswith(("http://", "https://")):
            continue
        local = saved.get(image) or save_image(image, path.stem, referer=get_field(text, "source"))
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
