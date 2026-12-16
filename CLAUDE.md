# Mise: notes for Claude

## Recipes

- Write every recipe in metric: ml / l, g / kg, cm / mm and °C. Keep teaspoons,
  tablespoons and pinches as they are. A US cup is 240 ml.
- `scripts/metric.py` does this automatically for imported recipes, the
  "Write a recipe" form and (on publish) hand-edited files. When you add or edit a
  recipe yourself, write it in metric or run `python3 scripts/metric.py <file>`.
- If a measurement is hard to convert (a can, a bunch, cups of something the owner
  may want weighed in grams), ask the owner instead of guessing.
- Run `python3 -m unittest discover tests` after changing scripts.
