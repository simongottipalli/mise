#!/usr/bin/env python3
"""Convert US/imperial measurements in recipe text to metric.

    "1 ½ cups basmati rice"        -> "360 ml basmati rice"
    "250 grams (½ lb.) chicken"    -> "250 grams chicken"
    "cubed to ½ inch"              -> "cubed to 1 cm"
    "at 390F or 200C"              -> "at 200 °C"

Teaspoons and tablespoons are kept as they are. Cups become millilitres (a
US cup is 240 ml): turning a cup of rice into grams depends on the ingredient,
so that's left for a person to decide.

Run `python3 scripts/metric.py _recipes/*.md` to convert recipe files in place.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3,
              "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875}
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
          "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
          "half": 0.5, "half an": 0.5, "half a": 0.5}

_F = "[½¼¾⅓⅔⅛⅜⅝⅞]"
_NUM = (rf"(?:\d+\s*{_F}|\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|{_F}"
        r"|\b(?:half an?|half|an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\b)")
_RANGE = rf"(?P<a>{_NUM})(?:\s*(?:-|–|to)\s*(?P<b>{_NUM}))?"

# unit pattern, metric unit, factor
_UNITS = [
    (r"fl\.?\s*oz\.?|fluid\s+ounces?", "ml", 29.57),
    (r"cups?\b|c\.(?=\s)", "ml", 240),
    (r"pints?\b|pt\.?(?=\s)", "ml", 473),
    (r"quarts?\b|qts?\.?(?=\s)", "ml", 946),
    (r"gallons?\b|gal\.?(?=\s)", "ml", 3785),
    (r"pounds?\b|lbs?\b\.?", "g", 453.6),
    (r"ounces?\b|oz\b\.?", "g", 28.35),
    (r"sticks?(?:\s+of)?(?=\s+butter)", "g", 113),
    (r"inch(?:es)?\b|in\.(?=\s)", "cm", 2.54),
]

_METRIC_QTY = rf"{_NUM}(?:\s*(?:-|–|to)\s*{_NUM})?\s*(?:ml|l|g|kg|cm|grams?|kilograms?|millilit(?:er|re)s?|lit(?:er|re)s?)\b"


def _value(text: str) -> float:
    text = text.strip().lower()
    if text in _WORDS:
        return _WORDS[text]
    total = 0.0
    for part in text.split():
        if part in _FRACTIONS:
            total += _FRACTIONS[part]
        elif "/" in part:
            top, bottom = part.split("/")
            total += int(top) / int(bottom)
        else:
            frac = part[-1] if part[-1] in _FRACTIONS else ""
            if frac:
                total += _FRACTIONS[frac]
                part = part[:-1]
            if part:
                total += float(part)
    return total


def _round(value: float, unit: str) -> float:
    if unit == "cm":
        if value < 2:  # "½ inch" is 1 cm in a kitchen, not 1.5
            return max(round(value), 1)
        return round(value * 2) / 2 if value < 10 else round(value)
    if unit == "°C":
        return round(value / 5) * 5
    step = 1 if value < 10 else 5 if value < 100 else 10
    return round(value / step) * step


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _amounts(values: list[float], unit: str) -> str:
    """Format one amount or a range, all in the same unit."""
    big = max(values)
    if unit == "ml" and big >= 1000:
        return " to ".join(_fmt(round(v / 100) / 10) for v in values) + " l"
    if unit == "g" and big >= 1000:
        return " to ".join(_fmt(round(v / 100) / 10) for v in values) + " kg"
    if unit == "cm" and big < 1:
        return " to ".join(_fmt(round(v * 10)) for v in values) + " mm"
    return " to ".join(_fmt(_round(v, unit)) for v in values) + f" {unit}"


def _convert_units(text: str) -> str:
    for unit_re, unit, factor in _UNITS:
        # "1 by ½ inch" -> "2.5 by 1 cm"
        def by(m: re.Match) -> str:
            a = _value(m.group("x")) * factor
            b = _value(m.group("y")) * factor
            return f"{_fmt(_round(a, unit))} by {_amounts([b], unit)}"
        text = re.sub(rf"(?P<x>{_NUM})\s*(?:by|x|×)\s*(?P<y>{_NUM})[\s-]*(?:{unit_re})", by, text,
                      flags=re.IGNORECASE)

        def one(m: re.Match) -> str:
            values = [_value(m.group("a")) * factor]
            if m.group("b"):
                values.append(_value(m.group("b")) * factor)
            return _amounts(values, unit)
        text = re.sub(rf"{_RANGE}[\s-]*(?:{unit_re})", one, text, flags=re.IGNORECASE)
    return text


def _convert_fahrenheit(text: str) -> str:
    def conv(m: re.Match) -> str:
        values = [(_value(m.group("a")) - 32) * 5 / 9]
        if m.group("b"):
            values.append((_value(m.group("b")) - 32) * 5 / 9)
        return " to ".join(_fmt(_round(v, "°C")) for v in values) + " °C"
    text = re.sub(rf"(?P<a>\d+)(?:\s*(?:-|–|to)\s*(?P<b>\d+))?(?:\s*(?:[°º]\s*F|degrees?\s+(?:F|[Ff]ahrenheit))\b|F\b)",
                  conv, text)
    # "200 °C or 200C", "200 °C (200C)" -> "200 °C"
    text = re.sub(r"(\d+ °C)\s*(?:or|/|\()\s*\d+\s*(?:°\s*)?C\b\)?", r"\1", text)
    text = re.sub(r"\d+\s*(?:°\s*)?C\b\s*(?:or|/|\()\s*(\d+ °C)\)?", r"\1", text)
    return text


def _drop_duplicates(text: str) -> str:
    """Keep one amount when the text gives both: '500 g (1.1 lb)' -> '500 g'."""
    # A metric amount followed by a bracket holding only another amount.
    text = re.sub(rf"({_METRIC_QTY}\.?)\s*\(\s*(?:about\s+|approx\.?\s+|~)?{_METRIC_QTY}\.?\s*\)",
                  r"\1", text, flags=re.IGNORECASE)
    return text


def to_metric(text: str) -> str:
    if not text:
        return text
    original = text
    text = _drop_duplicates(_convert_fahrenheit(text))
    text = _drop_duplicates(_convert_units(text))
    return text if text.strip() else original


def convert_file(path: Path) -> bool:
    """Convert a recipe file's servings, ingredients and steps. True if it changed."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return False
    _, front, body = text.split("---", 2)
    front = re.sub(r"^(servings:\s*)(.*)$", lambda m: m.group(1) + to_metric(m.group(2)), front,
                   flags=re.MULTILINE)
    new_body = "\n".join(line if line.lstrip().startswith(("<!--", "![", "http")) else to_metric(line)
                         for line in body.split("\n"))
    new = f"---{front}---{new_body}"
    if new != text:
        path.write_text(new, encoding="utf-8")
        return True
    return False


if __name__ == "__main__":
    for name in sys.argv[1:]:
        if convert_file(Path(name)):
            print(f"converted {name}")
