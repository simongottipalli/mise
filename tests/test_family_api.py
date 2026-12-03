"""The family service's issues must be understood by the cookbook scripts.

Run with: python -m unittest discover tests
"""

import datetime as dt
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "family-api"))

os.environ.setdefault("FAMILY_PASSWORD", "pannekake")
import server  # noqa: E402
import log_cook  # noqa: E402
import wishlist  # noqa: E402
import import_recipe  # noqa: E402
from recipe_files import get_field  # noqa: E402

TODAY = dt.date(2026, 12, 3)
FIXTURE = ROOT / "tests" / "fixtures" / "string_instructions.html"


class FamilyApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        Path("_recipes").mkdir()
        Path("_recipes/fiskesuppe.md").write_text('---\ntitle: "Fiskesuppe"\n---\n\nbody\n')

    def tearDown(self):
        for key in ("ISSUE_BODY", "ISSUE_TITLE"):
            os.environ.pop(key, None)
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_tokens(self):
        token = server.make_token("Mamma")
        self.assertEqual(server.read_token(token), "Mamma")
        self.assertIsNone(server.read_token(token[:-2] + "xx"))
        self.assertIsNone(server.read_token("garbage"))
        old = server.FAMILY_PASSWORD
        server.FAMILY_PASSWORD = "new password"  # changing the password signs everyone out
        self.assertIsNone(server.read_token(token))
        server.FAMILY_PASSWORD = old

    def test_made(self):
        title, body = server.build_issue("made", {"recipe": "fiskesuppe", "title": "Fiskesuppe",
                                                  "date": "2026-12-01", "approved": True}, "Mamma")
        self.assertTrue(title.startswith("Made"))
        _, _, summary = log_cook.log(body, TODAY)
        text = Path("_recipes/fiskesuppe.md").read_text()
        self.assertEqual(get_field(text, "last_made"), "2026-12-01")
        self.assertEqual(get_field(text, "last_made_by"), "Mamma")
        self.assertTrue(get_field(text, "tried"))
        self.assertIn("by Mamma", summary)
        # logging it yourself later clears the name
        log_cook.log(server.build_issue("made", {"recipe": "fiskesuppe"}, "x")[1].replace("Mamma", "_No response_")
                     .replace("### Added by\n\nx", "### Added by\n\n_No response_"), TODAY)
        self.assertIsNone(get_field(Path("_recipes/fiskesuppe.md").read_text(), "last_made_by"))

    def test_wish_and_unwish(self):
        title, body = server.build_issue("wish", {"dish": "Butter chicken", "notes": "Creamy!\nYum",
                                                  "link": "https://example.com"}, "Pappa")
        self.assertTrue(title.startswith("Wish"))
        path, dish = wishlist.add_wish(body, TODAY)
        text = path.read_text()
        self.assertIn('added_by: "Pappa"', text)
        self.assertIn("Creamy!\nYum", text)

        title, body = server.build_issue("unwish", {"wish": "butter-chicken", "dish": "Butter chicken"}, "Pappa")
        self.assertTrue(title.startswith("Remove wish"))
        os.environ.update(ISSUE_TITLE=title, ISSUE_BODY=body)
        self.assertEqual(wishlist.main(), 0)
        self.assertFalse(path.exists())

    def test_add_recipe(self):
        Path("_wishlist").mkdir()
        Path("_wishlist/skillingsboller.md").write_text('---\ndish: "Skillingsboller"\n---\n')
        title, body = server.build_issue("add", {"link": "https://example.com/boller",
                                                 "wish": "skillingsboller", "dish": "Skillingsboller"}, "Mormor")
        for prefix in ("Made", "Wish", "Remove wish"):
            self.assertFalse(title.startswith(prefix))  # goes to the import workflow
        os.environ.update(ISSUE_TITLE=title, ISSUE_BODY=body)
        self.assertEqual(import_recipe.find_url(title, body), "https://example.com/boller")
        code = import_recipe.main(["--html", str(FIXTURE), "--source-url", "https://example.com/boller",
                                   "--no-images", "--out", "_recipes"])
        self.assertEqual(code, 0)
        saved = Path("_recipes/skillingsboller-norske-kanelboller.md").read_text()
        self.assertIn('added_by: "Mormor"', saved)
        self.assertFalse(Path("_wishlist/skillingsboller.md").exists())

    def test_validation(self):
        bad = [("add", {"link": "javascript:alert(1)"}), ("add", {}), ("made", {"recipe": "../etc"}),
               ("made", {"recipe": "x", "date": "tomorrow"}), ("wish", {"dish": ""}),
               ("unwish", {"wish": "Bad Slug!"}), ("delete", {})]
        for kind, data in bad:
            with self.assertRaises(server.BadRequest, msg=(kind, data)):
                server.build_issue(kind, data, "Mamma")

    def test_rate_limit(self):
        limit = server.RateLimit(2, 60)
        self.assertTrue(limit.allow("a"))
        self.assertTrue(limit.allow("a"))
        self.assertFalse(limit.allow("a"))
        self.assertTrue(limit.allow("b"))


if __name__ == "__main__":
    unittest.main()
