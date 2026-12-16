"""Run with: python -m unittest discover tests"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from metric import convert_file, to_metric  # noqa: E402


class ToMetricTest(unittest.TestCase):
    def check(self, cases):
        for before, after in cases:
            with self.subTest(before):
                self.assertEqual(to_metric(before), after)

    def test_volumes(self):
        self.check([
            ("1 cup milk", "240 ml milk"),
            ("½ cup coconut milk", "120 ml coconut milk"),
            ("1 cup mystery powder", "240 ml mystery powder"),
            ("Add 1-2 cups of water", "Add 240 to 480 ml of water"),
            ("7 cups water", "1.7 l water"),
            ("2 cups (480 ml) milk", "480 ml milk"),
            ("4 fl oz cream", "120 ml cream"),
        ])

    def test_cups_of_solids_become_grams(self):
        self.check([
            ("1 ½ cups basmati rice", "290 g basmati rice"),
            ("1 1/2 cups flour", "190 g flour"),
            ("¼ to ½ cup bell pepper", "40 to 75 g bell pepper"),
            ("1 cup sugar (prefer organic)", "200 g sugar (prefer organic)"),
            ("½ cup brown sugar", "110 g brown sugar"),
            ("Add 2 cups of poha", "Add 200 g of poha"),
            ("1 cup fresh grated coconut", "80 g fresh grated coconut"),
            ("½ cup desiccated coconut", "45 g desiccated coconut"),
            ("½ cup ghee", "110 g ghee"),
            ("½ cup sour cream", "120 g sour cream"),
            ("2 cups ricotta", "490 g ricotta"),
            ("½ cup frozen corn kernels", "75 g frozen corn kernels"),
            ("1 tbsp cornstarch", "1 tbsp cornstarch"),
        ])

    def test_spoons_stay(self):
        self.check([
            ("2 tablespoons oil", "2 tablespoons oil"),
            ("½ tsp salt and 1 tbsp sugar", "½ tsp salt and 1 tbsp sugar"),
            ("1 pinch hing", "1 pinch hing"),
        ])

    def test_weights(self):
        self.check([
            ("1 lb ground beef", "450 g ground beef"),
            ("8 oz cream cheese", "230 g cream cheese"),
            ("3 pounds potatoes", "1.4 kg potatoes"),
            ("2 sticks butter", "230 g butter"),
            ("500 grams (1.1 lb) okra", "500 grams okra"),
            ("250 grams (½ lb.) chicken", "250 grams chicken"),
        ])

    def test_lengths(self):
        self.check([
            ("Chop them to half inch pieces", "Chop them to 1 cm pieces"),
            ("about 1 by ½ inch slices", "about 2.5 by 1 cm slices"),
            ("3 inch cinnamon", "7.5 cm cinnamon"),
            ("a 9-inch pan", "a 23 cm pan"),
            ("⅛ inch thick", "3 mm thick"),
        ])

    def test_temperatures(self):
        self.check([
            ("Bake at 390F or 200C.", "Bake at 200 °C."),
            ("Preheat to 350°F", "Preheat to 175 °C"),
            ("Preheat to 425 degrees F", "Preheat to 220 °C"),
            ("Heat to 180 degrees", "Heat to 180 degrees"),
            ("2 Fry the onions", "2 Fry the onions"),
        ])

    def test_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.md"
            path.write_text('---\ntitle: "Cake"\nservings: "1 9-inch cake"\n---\n\n'
                            "## Ingredients\n\n- 1 cup sugar\n- 1 cup water\n\n## Instructions\n\n1. Bake at 350°F.\n")
            self.assertTrue(convert_file(path))
            text = path.read_text()
            self.assertIn('servings: "1 23 cm cake"', text)
            self.assertIn("- 200 g sugar", text)
            self.assertIn("- 240 ml water", text)
            self.assertIn("1. Bake at 175 °C.", text)
            self.assertFalse(convert_file(path))  # already metric


if __name__ == "__main__":
    unittest.main()
