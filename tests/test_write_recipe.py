"""Run with: python -m unittest discover tests"""

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "family-api"))

os.environ.setdefault("FAMILY_PASSWORD", "pannekake")
import server  # noqa: E402
import write_recipe  # noqa: E402
from recipe_files import get_field  # noqa: E402

TODAY = dt.date(2026, 12, 9)


def body(**fields):
    labels = {"recipe": "Recipe", "title": "Title", "servings": "Servings", "time": "Total time",
              "tags": "Tags", "description": "Description", "ingredients": "Ingredients",
              "instructions": "Instructions", "notes": "Notes", "status": "Status", "by": "Added by"}
    return "\n\n".join(f"### {labels[k]}\n\n{v or '_No response_'}" for k, v in fields.items())


class WriteRecipeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_draft_then_finish(self):
        path, title, draft, new = write_recipe.write(body(
            title="Grandma's  waffles", ingredients="- 4 eggs\n5 dl milk", status="Draft: I'll finish it later",
            by="Mamma"), TODAY)
        self.assertEqual(path.as_posix(), "_recipes/grandmas-waffles.md")
        self.assertTrue(draft and new)
        text = path.read_text()
        self.assertIs(get_field(text, "draft"), True)
        self.assertEqual(get_field(text, "title"), "Grandma's waffles")
        self.assertEqual(get_field(text, "added_by"), "Mamma")
        self.assertIn("## Ingredients\n\n- 4 eggs\n- 5 dl milk", text)
        self.assertNotIn("## Instructions", text)

        # Things added meanwhile (a photo, a cook) are kept when the draft is continued.
        path.write_text(text.replace("added:", 'image: "/assets/images/recipes/w.jpg"\ntried: true\nadded:')
                        + "\n## Serving\n\nWith jam.\n")
        path, _, draft, new = write_recipe.write(body(
            recipe="grandmas-waffles", title="Grandma's waffles", servings="8 waffles", tags="Breakfast, family",
            description="Crispy.", ingredients="4 eggs\n5 dl milk\nFor the topping:\nJam",
            instructions="1. Whisk.\n2) Rest 15 minutes.", notes="- Best with sour cream.", status="Finished"), TODAY)
        self.assertFalse(draft or new)
        text = path.read_text()
        self.assertIsNone(get_field(text, "draft"))
        self.assertEqual(get_field(text, "image"), "/assets/images/recipes/w.jpg")
        self.assertIs(get_field(text, "tried"), True)
        self.assertEqual(get_field(text, "tags"), ["breakfast", "family"])
        self.assertEqual(get_field(text, "servings"), "8 waffles")
        self.assertIn("Crispy.\n\n## Ingredients\n\n- 4 eggs\n- 5 dl milk\n\n### For the topping\n\n- Jam", text)
        self.assertIn("## Instructions\n\n1. Whisk.\n1. Rest 15 minutes.", text)
        self.assertIn("## Notes\n\n- Best with sour cream.", text)
        self.assertIn("## Serving\n\nWith jam.", text)
        self.assertEqual(text.count("## Ingredients"), 1)

    def test_errors(self):
        with self.assertRaises(write_recipe.WriteError):
            write_recipe.write(body(title=""), TODAY)
        with self.assertRaises(write_recipe.WriteError):  # finishing needs ingredients and steps
            write_recipe.write(body(title="Soup", ingredients="water", status="Finished"), TODAY)
        with self.assertRaises(write_recipe.WriteError):
            write_recipe.write(body(recipe="missing", title="Soup"), TODAY)
        write_recipe.write(body(title="Soup"), TODAY)
        with self.assertRaises(write_recipe.WriteError):  # no silent overwrite
            write_recipe.write(body(title="soup"), TODAY)

    def test_family_api(self):
        title, issue = server.build_issue("write", {
            "title": "Fiskesuppe", "ingredients": "### fish\n500 g cod", "instructions": "Boil.",
            "notes": "Line one\n\nLine two", "tags": "soup", "finished": True}, "Pappa")
        self.assertTrue(title.startswith("Write recipe"))
        path, _, draft, _ = write_recipe.write(issue, TODAY)
        text = path.read_text()
        self.assertFalse(draft)
        self.assertIn("- fish\n- 500 g cod", text)
        self.assertIn("Line one\n\nLine two", text)
        self.assertEqual(get_field(text, "added_by"), "Pappa")
        _, issue = server.build_issue("write", {"recipe": "fiskesuppe", "title": "Fiskesuppe"}, "Pappa")
        self.assertTrue(write_recipe.write(issue, TODAY)[2])  # saved as a draft again
        with self.assertRaises(server.BadRequest):
            server.build_issue("write", {"recipe": "../x", "title": "x"}, "Pappa")


if __name__ == "__main__":
    unittest.main()
