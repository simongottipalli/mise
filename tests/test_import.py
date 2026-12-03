"""Run with: python -m unittest discover tests"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import import_recipe as ir  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def convert(name: str, url: str = "https://example.com/r") -> str:
    with tempfile.TemporaryDirectory() as tmp:
        code = ir.main(["--html", str(FIXTURES / name), "--source-url", url,
                        "--out", tmp, "--date", "2026-12-03", "--no-images"])
        assert code == 0
        return next(Path(tmp).glob("*.md")).read_text(encoding="utf-8")


class ConverterTests(unittest.TestCase):
    def test_graph_with_sections(self):
        md = convert("graph_sections.html")
        self.assertIn('title: "Grandma\'s Lasagna & Garlic Bread"', md)
        self.assertIn('servings: "8 servings"', md)
        self.assertIn('total_time: "1 h 45 min"', md)
        self.assertIn('image: "https://example.com/lasagna.jpg"', md)
        self.assertIn("### Sauce", md)
        self.assertIn("2. Bake at 190°C for 45 min.", md)
        self.assertIn("{% raw %}", md)  # protects the {{ }} ingredient
        self.assertNotIn("a very very long keyword", md)
        self.assertIn("tried: false", md)

    def test_single_string_instructions(self):
        md = convert("string_instructions.html")
        self.assertIn('title: "Skillingsboller (Norske kanelboller)"', md)
        self.assertIn("1. Varm melken.\n2. Bland alt sammen.\n3. Stek i 10 min.", md)
        self.assertIn('total_time: "2 h 30 min"', md)
        self.assertIn('servings: "16"', md)

    def test_no_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = ir.main(["--html", str(FIXTURES / "no_recipe.html"), "--out", tmp])
            self.assertEqual(code, 1)

    def test_helpers(self):
        self.assertEqual(ir.duration("PT90M"), "1 h 30 min")
        self.assertEqual(ir.duration("PT0S"), "")
        self.assertEqual(ir.duration("about an hour"), "about an hour")
        self.assertEqual(ir.slugify("Grøt med æbler & Kanel"), "grot-med-aebler-kanel")
        self.assertEqual(ir.tidy_brackets("1 ½ cups poha ((beaten rice flakes )(thick to medium flakes))"),
                         "1 ½ cups poha (beaten rice flakes, thick to medium flakes)")
        self.assertEqual(ir.tidy_brackets("2 tbsp coriander ( chopped)"), "2 tbsp coriander (chopped)")
        self.assertEqual(ir.tags({"recipeCategory": "Breakfast", "recipeCuisine": "Indian",
                                  "keywords": "poha, how to make poha, poha recipe, indian breakfast",
                                  "recipeIngredient": ["1 1/2 cups poha", "1 onion", "2 tbsp peanuts"]}),
                         ["breakfast", "indian", "poha", "vegetarian"])
        self.assertEqual(ir.tags({"name": "Creamy Chicken and Bacon Pasta", "recipeCategory": "Dinner",
                                  "recipeCuisine": "Western",
                                  "recipeIngredient": ["180 g fettuccine", "150 g bacon", "180 g chicken breast"]}),
                         ["main", "italian", "pasta", "chicken", "pork"])
        self.assertEqual(ir.tags({"name": "Sheera", "recipeCategory": "Dessert / Sweet",
                                  "recipeCuisine": "Indian", "recipeIngredient": ["1/2 cup suji", "ghee"]}),
                         ["dessert", "sweet", "indian", "vegetarian"])
        self.assertEqual(ir.tags({"name": "Pad Thai", "recipeIngredient": ["noodles", "2 tbsp fish sauce", "1 eggplant"]}),
                         [])
        self.assertEqual(ir.find_url("Add https://x.no/oppskrift/1. please"), "https://x.no/oppskrift/1")


if __name__ == "__main__":
    unittest.main()
