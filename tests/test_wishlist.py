"""Run with: python -m unittest discover tests"""

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import import_recipe  # noqa: E402
import wishlist  # noqa: E402

TODAY = dt.date(2026, 12, 3)
FIXTURE = ROOT / "tests" / "fixtures" / "string_instructions.html"


def wish_body(dish="Butter Chicken", notes="_No response_", link="_No response_"):
    return f"### Dish\n\n{dish}\n\n### Notes\n\n{notes}\n\n### Inspiration link\n\n{link}"


class WishlistTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.environ.pop("ISSUE_BODY", None)
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_add(self):
        path, dish = wishlist.add_wish(
            wish_body(notes="Had it at a place in Grünerløkka.\nVery creamy.", link="see https://example.com/bc"), TODAY)
        self.assertEqual(path.as_posix(), "_wishlist/butter-chicken.md")
        text = path.read_text()
        self.assertIn('dish: "Butter Chicken"', text)
        self.assertIn('link: "https://example.com/bc"', text)
        self.assertIn("added: 2026-12-03", text)
        self.assertTrue(text.endswith("Very creamy.\n"))

    def test_minimal_and_duplicates(self):
        path, _ = wishlist.add_wish(wish_body(dish="  Rogan   josh "), TODAY)
        self.assertEqual(path.read_text(), '---\ndish: "Rogan josh"\nadded: 2026-12-03\n---\n')
        with self.assertRaises(wishlist.WishError):
            wishlist.add_wish(wish_body(dish="Rogan Josh"), TODAY)
        with self.assertRaises(wishlist.WishError):
            wishlist.add_wish(wish_body(dish="_No response_"), TODAY)

    def test_import_removes_wish(self):
        wishlist.add_wish(wish_body(dish="Skillingsboller"), TODAY)
        os.environ["ISSUE_BODY"] = ("### Recipe link\n\nhttps://example.com/boller\n\n"
                                    "### Wishlist dish\n\nskillingsboller")
        code = import_recipe.main(["--html", str(FIXTURE), "--source-url", "https://example.com/boller",
                                   "--no-images", "--date", "2026-12-03"])
        self.assertEqual(code, 0)
        self.assertFalse(Path("_wishlist/skillingsboller.md").exists())
        self.assertIsNone(wishlist.remove_wish("does-not-exist"))


if __name__ == "__main__":
    unittest.main()
