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
last_made: 2026-11-29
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

To split ingredients or steps into sections, put a heading like `### For the marinade`
above each group. Imported recipes get the ingredient headings from the original page
when it uses the WP Recipe Maker recipe card (many food blogs do).

**No photo?** If a recipe you wrote yourself has no `image`, the site looks for a
photo of the dish on [Wikimedia Commons](https://commons.wikimedia.org) the next
time it's published, saves it in the repo, and shows who took it and its licence
under the photo. To stay clear of copyright and trademark problems it only uses
photos that are public domain, CC0, CC BY or CC BY-SA, that Commons doesn't mark
with any restriction (trademarks, logos, identifiable people), and whose file name
doesn't point to a brand, packaging or a restaurant. Don't like the photo? Replace
the `image` line with your own (and remove the `image_…` credit lines), or add
`find_photo: false` to keep the recipe without a photo.

Tags work best in this order: the course (`breakfast`, `main`, `side`, `dessert`, `snack`),
the cuisine (`indian`, `italian`), the kind of dish (`pasta`, `curry`, `biryani`), and then
what's in it (`chicken`, `pork`, `beef`, `fish`) or `vegetarian`. Recipes added from a link
get tags in this order automatically, and you can change them afterwards.

## Metric measurements 📏

Recipes are kept in metric. Cups of solid ingredients (rice, flour, sugar, dal,
chopped vegetables…) become grams, using the weight of a cup of that ingredient
listed in `scripts/metric.py`. Liquids, and anything not on that list, become
millilitres (1 cup = 240 ml). Pounds and ounces become grams, inches become centimetres and °F becomes °C. Teaspoons,
tablespoons and pinches stay as they are. This happens on its own for recipes
added from a link or with **Write a recipe**, and recipes typed straight into
GitHub are converted the next time the site is published. Convert by hand with
`python3 scripts/metric.py _recipes/*.md`.

## Drafts: write a recipe a bit at a time ✎

Tap **✎ Write a recipe yourself** at the bottom of the home page (or **No link?
Write the recipe yourself** in the "Add a recipe" form). Fill in what you have:
a name, ingredients and steps one per line, and notes. A line ending in ":" (like
"For the sauce:") starts a group of ingredients or a section of steps.

- **Save draft** saves it even if it's half done. It shows up in the cookbook
  with a yellow **✎ Draft** label, and the **✎ Drafts** button on the home page
  shows only drafts.
- **Continue writing** on a draft's page opens the same form with everything
  filled in. Pick up where you left off, then **Save draft** again or **Finish recipe**.
- **Finish recipe** needs ingredients and steps, and removes the Draft label.

Whatever you type is also kept on your phone until it's sent, so closing the form
by accident doesn't lose it. A draft is an ordinary recipe file with `draft: true`,
so you can also start one by hand, or remove that line to finish it.

## Editing and notes

Every recipe page has an **Edit on GitHub** link. Tap the pencil icon on GitHub
to change anything, like adding your own tips under **Notes**. The site updates
a minute after you save.

## Logging when you cook something 🍳

Every recipe page has an **I made this** button. It opens a short form with the
recipe already filled in:

- **When did you make it?** Leave it empty for today, or write "yesterday" or a date.
- **Tried & approved:** tick this if you liked it, and the recipe gets the green seal.

Submit it, and a minute later the recipe shows **Last made 3 Dec 2026 · 4 times**,
and the card on the home page shows when you last made it.

Tried recipes get a green seal, and the **✓ Tried** button on the home page shows
only those. You can also set `tried: true`, `last_made: 2026-12-03` or
`times_made: 4` by editing the recipe file directly.

## Wishlist ⭐

The **Wishlist** page holds dishes you want to try but don't have a recipe for yet.

- **+ Add a dish** opens a short form: the dish, optional notes (where you had it,
  who recommended it) and an optional inspiration link.
- **🔍 Find a recipe** searches the web for the dish.
- **Found one: add it** opens the usual "Add recipe" form, linked to that dish.
  Paste the recipe link, and once it's imported the dish leaves the wishlist by itself.
- **Remove** deletes a dish you've lost interest in (or wrote up by hand).

Each dish is a small file in the `_wishlist` folder, so you can also add or edit them there.

## Family access (no GitHub account needed) 👨‍👩‍👧

With the family service running, the site's buttons open its own forms
instead of GitHub. Family members enter their name and the family password
once per phone. Recipes, cooks and wishes then show who added them.

The service lives in `family-api/` and runs on Sliplane. It checks the
password and opens the same GitHub issues you would, using a GitHub key that
can **only** open issues on this repo. If the password ever leaks, change it in
Sliplane: everyone is signed out and needs the new one.

**Setup**

1. **GitHub key:** on GitHub go to Settings → Developer settings → Personal access
   tokens → Fine-grained tokens → Generate new token. Repository access: *Only
   select repositories* → `mise`. Permissions: **Issues → Read and write**
   (nothing else). Copy the token.
2. **Sliplane:** deploy a new service from this GitHub repo, branch `main`, with
   - Dockerfile path `/family-api/Dockerfile` and Docker context `/family-api`
   - public HTTP, port `8080`, health check path `/health`
   - environment variables:
     - `GITHUB_TOKEN`: the token from step 1
     - `GITHUB_REPO`: `simongottipalli/mise`
     - `FAMILY_PASSWORD`: a password for the family
     - `ALLOWED_ORIGIN`: `https://simongottipalli.github.io`
3. In the service settings, turn off **Automatically deploy new commits**, so a
   new recipe doesn't rebuild the service. Redeploy by hand if `family-api/` changes.
4. Put the service's address in `_config.yml` as `family_api:` (for example
   `family_api: "https://mise-family.sliplane.app"`).

Without `family_api`, the buttons use GitHub's forms as before. Signed-in family
members can always pick **Use GitHub instead**.

## Photos

Photos are saved in the repo (`assets/images/recipes/`), shrunk to 1200 pixels
wide, so they keep working even if the original website changes. If you add a
recipe by hand with `image: "https://…"`, the photo is downloaded automatically
the next time the site is published. You can also upload your own photo to that
folder and point `image:` at it, like `image: "/assets/images/recipes/waffles.jpg"`.

## Cooking from your phone

- Tap ingredients to tick them off (remembered for a few hours).
- Tap a step to highlight where you are.
- **Keep screen on** stops your phone from going to sleep while you cook.
- Search and the tag buttons on the home page help you find recipes.

## When an import fails

The issue gets a comment explaining why and stays open. Common reasons:

- **The site blocks automated downloads** (error 403). The importer then tries
  again looking like Chrome, and then the Internet Archive's saved copy of the
  page. If all three fail (the comment lists each), add the recipe by hand.
- **The page has no recipe data.** The importer reads the hidden schema.org
  "Recipe" data that most recipe sites include. Pages without it, like a recipe
  inside a blog post with no recipe card, need to be added by hand.

## How it works

| File | What it does |
| --- | --- |
| `scripts/import_recipe.py` | Downloads a recipe page and writes the markdown file |
| `scripts/log_cook.py` | Records an "I made this" entry in the recipe file |
| `scripts/localize_images.py` | Downloads any linked photos into the repo |
| `scripts/find_photos.py` | Finds a freely licensed photo for hand-written recipes without one |
| `scripts/metric.py` | Converts cups, pounds, inches and °F to metric |
| `scripts/wishlist.py` | Adds a dish to the wishlist (`_wishlist/`) |
| `scripts/write_recipe.py` | Saves a recipe typed into "Write a recipe", as a draft or finished |
| `.github/workflows/import-recipe.yml` | Runs the import when an issue with a link is opened |
| `.github/workflows/log-cook.yml` | Runs the cook log when a "Made …" issue is opened |
| `.github/workflows/wishlist.yml` | Adds a dish when a "Wish …" issue is opened |
| `.github/workflows/write-recipe.yml` | Saves a recipe when a "Write recipe …" issue is opened |
| `.github/workflows/publish-site.yml` | Saves photos, builds the website with Jekyll and publishes it |
| `_recipes/` | Your recipes |
| `_wishlist/` | Dishes on your wishlist |
| `_layouts/`, `assets/`, `index.html`, `wishlist.html` | The website's design (`assets/family.js` has the family forms) |
| `family-api/` | The family service for Sliplane |

Test the importer locally with `python3 scripts/import_recipe.py <url>`, or
run the tests with `python3 -m unittest discover tests`.
