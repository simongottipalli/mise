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

    def test_ingredient_groups(self):
        md = convert("ingredient_groups.html")
        self.assertIn("## Ingredients\n\n- 500 g chicken\n\n### For marinade & spice\n\n- 1 tsp salt\n"
                      "- 250 g yogurt\n\n### Rice\n\n- 190 g basmati rice\n\n## Instructions", md)

    def test_ingredient_groups_ignored_when_counts_differ(self):
        page = (FIXTURES / "ingredient_groups.html").read_text(encoding="utf-8")
        self.assertEqual(ir.ingredient_groups(page, 5), [])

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


class FetchFallbackTests(unittest.TestCase):
    """fetch_recipe tries the next way to download when a site blocks us."""

    RECIPE_PAGE = (FIXTURES / "string_instructions.html").read_text(encoding="utf-8")
    NO_RECIPE = (FIXTURES / "no_recipe.html").read_text(encoding="utf-8")

    def run_with(self, *results):
        calls = []

        def make(name, result):
            def fetcher(url):
                calls.append((name, url))
                if isinstance(result, Exception):
                    raise result
                return result
            return fetcher

        fetchers = [(f"way {i}", make(f"way {i}", r)) for i, r in enumerate(results)]
        # The first fetcher stands in for fetch_direct, which decides whether to go on.
        original_direct, original_fetchers = ir.fetch_direct, ir.FETCHERS
        ir.fetch_direct = fetchers[0][1]
        ir.FETCHERS = fetchers
        try:
            return ir.fetch_recipe("https://example.com/r/#wprm-recipe-container-1"), calls
        finally:
            ir.fetch_direct, ir.FETCHERS = original_direct, original_fetchers

    def test_direct_success_tries_nothing_else(self):
        (recipe, _), calls = self.run_with(self.RECIPE_PAGE, AssertionError("not called"))
        self.assertEqual(recipe["name"], "Skillingsboller (Norske kanelboller)")
        self.assertEqual(calls, [("way 0", "https://example.com/r/")])  # fragment dropped

    def test_blocked_falls_back(self):
        (recipe, _), calls = self.run_with(ir.FetchError("error 403", blocked=True),
                                           ir.FetchError("error 403", blocked=True),
                                           self.RECIPE_PAGE)
        self.assertEqual(len(calls), 3)
        self.assertIn("Skillingsboller", recipe["name"])

    def test_challenge_page_without_recipe_falls_back(self):
        (recipe, _), calls = self.run_with(self.NO_RECIPE, self.RECIPE_PAGE)
        self.assertEqual(len(calls), 2)

    def test_missing_page_is_not_retried(self):
        with self.assertRaises(ir.RecipeError) as ctx:
            self.run_with(ir.FetchError("error 404"), AssertionError("not called"))
        self.assertIn("error 404", str(ctx.exception))

    def test_all_blocked_lists_every_attempt(self):
        with self.assertRaises(ir.RecipeError) as ctx:
            self.run_with(ir.FetchError("error 403", blocked=True),
                          ir.FetchError("error 403", blocked=True),
                          ir.FetchError("error 404"))
        message = str(ctx.exception)
        self.assertIn("way 0 (error 403), way 1 (error 403) and way 2 (error 404)", message)
        self.assertIn("by hand", message)

    def test_no_recipe_anywhere(self):
        with self.assertRaises(ir.RecipeError) as ctx:
            self.run_with(self.NO_RECIPE, self.NO_RECIPE, self.NO_RECIPE)
        self.assertIn("no schema.org Recipe", str(ctx.exception))


class ArchiveRetryTests(unittest.TestCase):
    def setUp(self):
        self.original = ir.fetch_direct, ir.ARCHIVE_RETRY_WAITS
        ir.ARCHIVE_RETRY_WAITS = (0, 0)

    def tearDown(self):
        ir.fetch_direct, ir.ARCHIVE_RETRY_WAITS = self.original

    def answers(self, *results):
        calls = []

        def fake(url):
            result = results[len(calls)]
            calls.append(url)
            if isinstance(result, Exception):
                raise result
            return result
        ir.fetch_direct = fake
        return calls

    def test_retries_when_refused(self):
        calls = self.answers(ir.FetchError("refused", unreachable=True),
                             ir.FetchError("error 429", blocked=True), "<html>ok</html>")
        self.assertEqual(ir.fetch_archived("https://example.com/r"), "<html>ok</html>")
        self.assertEqual(calls, ["https://web.archive.org/web/2id_/https://example.com/r"] * 3)

    def test_gives_up_after_retries(self):
        calls = self.answers(*[ir.FetchError("refused", unreachable=True)] * 3)
        with self.assertRaises(ir.FetchError):
            ir.fetch_archived("https://example.com/r")
        self.assertEqual(len(calls), 3)

    def test_not_archived_is_not_retried(self):
        calls = self.answers(ir.FetchError("error 404"))
        with self.assertRaises(ir.FetchError):
            ir.fetch_archived("https://example.com/r")
        self.assertEqual(len(calls), 1)
