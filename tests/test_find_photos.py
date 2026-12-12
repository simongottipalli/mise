"""Run with: python -m unittest discover tests"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import find_photos  # noqa: E402
from recipe_files import get_field  # noqa: E402


def page(title, licence="CC BY-SA 4.0", width=2000, mime="image/jpeg", restrictions="",
         artist='<a href="//commons.wikimedia.org/wiki/User:Cook">Jane Cook</a>', categories="Lasagna|Italian cuisine"):
    return {
        "title": f"File:{title}",
        "imageinfo": [{
            "url": f"https://upload.wikimedia.org/{title}",
            "thumburl": f"https://upload.wikimedia.org/thumb/{title}",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title}",
            "width": width, "mime": mime,
            "extmetadata": {
                "LicenseShortName": {"value": licence},
                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
                "Artist": {"value": artist},
                "Restrictions": {"value": restrictions},
                "Categories": {"value": categories},
            },
        }],
    }


class PickTests(unittest.TestCase):
    def test_takes_first_safe_photo(self):
        choice = find_photos.pick([page("Lasagna homemade.jpg")], "lasagna")
        self.assertEqual(choice["credit"], "Jane Cook")
        self.assertEqual(choice["license"], "CC BY-SA 4.0")
        self.assertEqual(choice["url"], "https://upload.wikimedia.org/thumb/Lasagna homemade.jpg")
        self.assertTrue(choice["source"].startswith("https://commons.wikimedia.org/wiki/File:"))

    def test_skips_unsafe_photos(self):
        unsafe = [
            page("Lasagna nc.jpg", licence="CC BY-NC 2.0"),
            page("Lasagna nd.jpg", licence="CC BY-ND 4.0"),
            page("Lasagna gfdl.jpg", licence="GFDL"),
            page("Lasagna tm.jpg", restrictions="trademarked"),
            page("Lasagna person.jpg", restrictions="personality"),
            page("Barilla lasagna box.jpg"),
            page("Frozen lasagna packaging.jpg"),
            page("Lasagna logo.png", mime="image/png"),
            page("Lasagna tiny.jpg", width=300),
            page("Lasagna diagram.svg", mime="image/svg+xml"),
            page("Pizza.jpg", categories="Pizza"),          # not the dish
            page("Lasagna the cat.jpg", categories="Cats named Lasagna"),  # not food
        ]
        self.assertIsNone(find_photos.pick(unsafe, "lasagna"))
        choice = find_photos.pick(unsafe + [page("Lasagne al forno.jpg", licence="Public domain", artist="")],
                                  "lasagna")
        self.assertEqual(choice["source"], "https://commons.wikimedia.org/wiki/File:Lasagne al forno.jpg")
        self.assertEqual(choice["credit"], "Unknown author")

    def test_all_words_of_the_dish_must_match(self):
        self.assertIsNone(find_photos.pick([page("Chicken curry.jpg", categories="Curry")], "chilli chicken"))
        self.assertIsNotNone(find_photos.pick([page("Chilli chicken.jpg", categories="Indo-Chinese cuisine")], "chilli chicken"))

    def test_must_be_food(self):
        deer = page("Sambar deer skeleton at MAV-USP.jpg", categories="Rusa unicolor skeletons|Museums")
        dish = page("Sambar with idli.jpg", categories="Sambar (dish)|Cuisine of Tamil Nadu")
        self.assertIsNone(find_photos.pick([deer], "sambar"))
        self.assertEqual(find_photos.pick([deer, dish], "sambar")["source"],
                         "https://commons.wikimedia.org/wiki/File:Sambar with idli.jpg")

    def test_search_terms(self):
        self.assertEqual(find_photos.search_terms("Chilli Chicken (Crispy Restaurant Style)"), ["chilli chicken"])
        self.assertEqual(find_photos.search_terms("Bhindi Fry (Okra Stir Fry)"),
                         ["bhindi fry okra stir fry", "bhindi fry"])


class AddPhotoTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(find_photos.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        Path("_recipes").mkdir()

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def recipe(self, name, front):
        path = Path("_recipes") / f"{name}.md"
        path.write_text(f"---\n{front}\n---\n\n## Ingredients\n", encoding="utf-8")
        return path

    def test_adds_photo_and_credit(self):
        path = self.recipe("lasagna", 'title: "Lasagna"\ndraft: true')
        with mock.patch.object(find_photos, "candidates", return_value=[page("Lasagna.jpg")]), \
             mock.patch.object(find_photos, "save_image", return_value="/assets/images/recipes/lasagna.jpg") as save:
            self.assertTrue(find_photos.add_photo(path))
        self.assertEqual(save.call_args.kwargs["user_agent"], find_photos.USER_AGENT)
        text = path.read_text(encoding="utf-8")
        self.assertEqual(get_field(text, "image"), "/assets/images/recipes/lasagna.jpg")
        self.assertEqual(get_field(text, "image_credit"), "Jane Cook")
        self.assertEqual(get_field(text, "image_license"), "CC BY-SA 4.0")
        self.assertEqual(get_field(text, "image_source"), "https://commons.wikimedia.org/wiki/File:Lasagna.jpg")
        self.assertTrue(get_field(text, "draft"))

    def test_leaves_other_recipes_alone(self):
        paths = [
            self.recipe("has-photo", 'title: "Waffles"\nimage: "/assets/images/recipes/waffles.jpg"'),
            self.recipe("imported", 'title: "Poha"\nsource: "https://example.com/poha"'),
            self.recipe("opted-out", 'title: "Soup"\nfind_photo: false'),
        ]
        with mock.patch.object(find_photos, "candidates") as search:
            for path in paths:
                self.assertFalse(find_photos.add_photo(path))
            search.assert_not_called()

    def test_nothing_found_or_offline(self):
        path = self.recipe("lasagna", 'title: "Lasagna"')
        with mock.patch.object(find_photos, "candidates", return_value=[]):
            self.assertFalse(find_photos.add_photo(path))
        with mock.patch.object(find_photos, "_api", side_effect=find_photos.urllib.error.URLError("offline")):
            self.assertFalse(find_photos.add_photo(path))
        self.assertIsNone(get_field(path.read_text(encoding="utf-8"), "image"))


if __name__ == "__main__":
    unittest.main()
