"""Run with: python -m unittest discover tests"""

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import log_cook  # noqa: E402
from recipe_files import get_field  # noqa: E402

RECIPE = '''---
title: "Kanda Poha"
tags: ["breakfast"]
tried: false  # change to true once you've made it and liked it
---

## Ingredients
'''

TODAY = dt.date(2026, 12, 3)


def body(recipe="kanda-poha", when="_No response_", approved=False):
    box = "X" if approved else " "
    return (f"### Recipe\n\n{recipe}\n\n### When did you make it?\n\n{when}\n\n"
            f"### Verdict\n\n- [{box}] Tried & approved, give it the green seal")


class LogCookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        Path("_recipes").mkdir()
        self.path = Path("_recipes/kanda-poha.md")
        self.path.write_text(RECIPE, encoding="utf-8")

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def field(self, key):
        return get_field(self.path.read_text(encoding="utf-8"), key)

    def test_first_cook_today(self):
        _, title, summary = log_cook.log(body(), TODAY)
        self.assertEqual(self.field("last_made"), "2026-12-03")
        self.assertEqual(self.field("times_made"), "1")
        self.assertFalse(self.field("tried"))
        self.assertIn("first time", summary)

    def test_approve_and_count(self):
        log_cook.log(body(), TODAY)
        log_cook.log(body(approved=True, when="yesterday"), TODAY)
        self.assertEqual(self.field("times_made"), "2")
        self.assertTrue(self.field("tried"))
        # an older date doesn't move "last made" backwards
        self.assertEqual(self.field("last_made"), "2026-12-03")

    def test_dates_and_lookup(self):
        log_cook.log(body(recipe="https://x.github.io/mise/recipes/kanda-poha/", when="01.11.2026"), dt.date(2026, 11, 2))
        self.assertEqual(self.field("last_made"), "2026-11-01")
        log_cook.log(body(recipe="Kanda Poha", when="2026-11-20"), TODAY)
        self.assertEqual(self.field("last_made"), "2026-11-20")

    def test_errors(self):
        with self.assertRaises(log_cook.LogError):
            log_cook.log(body(recipe="nope"), TODAY)
        with self.assertRaises(log_cook.LogError):
            log_cook.log(body(when="next week"), TODAY)
        with self.assertRaises(log_cook.LogError):
            log_cook.log(body(when="2027-01-01"), TODAY)

    def test_body_unchanged(self):
        log_cook.log(body(), TODAY)
        text = self.path.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("---\n\n## Ingredients\n"))
        self.assertIn('tags: ["breakfast"]', text)


if __name__ == "__main__":
    unittest.main()
