# Mise 🍲

Mise en place means "putting in place" in French, and chefs use it for preparing and setting out all your ingredients before you start cooking. Mise on its own is pronounced "meez", and in professional kitchens it's common shorthand for the whole idea.

A recipe website made from plain markdown files, hosted free on GitHub Pages.
Add a recipe by pasting a link into a GitHub issue. GitHub converts the page,
saves the markdown file and updates the website on its own.

## One-time setup

1. Put these files in a GitHub repository (they're probably there already if you're reading this on GitHub).
2. Go to **Settings → Pages** and set **Source** to **GitHub Actions**.
3. Go to the **Actions** tab, open **Publish site** and click **Run workflow** once.
   Your site will be at `https://<your-username>.github.io/<repo-name>/`.
4. Optional: open the site in Safari on your iPhone, tap **Share → Add to Home Screen**.

To rename the cookbook, change `title` and `description` in `_config.yml`.

## Adding a recipe

**From a link:** tap **+ Add recipe** on the website (or open a new issue in this
repo) and paste the recipe link. You can also just paste the link as the issue title.
After about a minute the issue gets a reply with a link to the new recipe and closes itself.

Only you and people you've added as collaborators can add recipes this way.

**By hand** (for family recipes, or sites that can't be imported): create a new
file in the `_recipes` folder, for example `_recipes/grandmas-waffles.md`:

```markdown
---
title: "Grandma's waffles"
servings: "8 waffles"
total_time: "30 min"
tags: ["breakfast", "family"]
image: "https://link-to-a-photo.jpg"
added: 2026-12-03
tried: true
---

## Ingredients

- 4 eggs
- 5 dl milk

## Instructions

1. Whisk the eggs and sugar.
2. Add the rest and let it rest for 15 minutes.

## Notes

- Best with sour cream and jam.
```

Only `title` is required. Leave out any line you don't need.

## Editing and notes

Every recipe page has an **Edit on GitHub** link. Tap the pencil icon on GitHub
to change anything, like adding your own tips under **Notes**. The site updates
a minute after you save.

## Marking a recipe as tried ✓

Once you've cooked a recipe and you're happy with it, give it the
**Tried & approved** seal: on the recipe page tap **Not tried yet · mark as tried**,
change `tried: false` to `tried: true`, and tap **Commit changes**.

Tried recipes get a green seal on the home page and the recipe page, and the
**✓ Tried** button on the home page shows only those.

## Cooking from your phone

- Tap ingredients to tick them off (remembered for a few hours).
- Tap a step to highlight where you are.
- **Keep screen on** stops your phone from going to sleep while you cook.
- Search and the tag buttons on the home page help you find recipes.

## When an import fails

The issue gets a comment explaining why and stays open. Common reasons:

- **The site blocks automated downloads** (error 403). Add the recipe by hand.
- **The page has no recipe data.** The importer reads the hidden schema.org
  "Recipe" data that most recipe sites include. Pages without it, like a recipe
  inside a blog post with no recipe card, need to be added by hand.

Photos are linked from the original website, not copied. If a site removes its
photo, replace the `image` line with another link, or delete it.

## How it works

| File | What it does |
| --- | --- |
| `scripts/import_recipe.py` | Downloads a recipe page and writes the markdown file (Python, no extra packages) |
| `.github/workflows/import-recipe.yml` | Runs the import when an issue is opened, then replies and closes it |
| `.github/workflows/publish-site.yml` | Builds the website with Jekyll and publishes it to GitHub Pages |
| `_recipes/` | Your recipes |
| `_layouts/`, `assets/`, `index.html` | The website's design |

Test the importer locally with `python3 scripts/import_recipe.py <url>`, or
run the tests with `python3 -m unittest discover tests`.
