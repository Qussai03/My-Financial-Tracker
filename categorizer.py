"""Manual categorization of transactions.

Each transaction description is normalized into a stable "merchant key". The app
remembers which category you assigned to each key in categories.json and applies
it silently on future runs. It never guesses: any key it has not seen before is
shown to you for a one-time manual tag.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

# The spending buckets. Every category (including "other") is drawn on the
# spending pie. Add more here anytime — the number shown in the tagging prompt is
# just this list's order, so append at the end to keep saved habits stable.
CATEGORIES = [
    "groceries",
    "dining",         # eating out: restaurants, coffee, takeout
    "rent",
    "electricity",
    "internet",       # wifi / ISP
    "gas",
    "subscriptions",  # recurring services: Spotify, Netflix, HBO
    "entertainment",  # games, events, movies
    "investing",
    "retail",         # big-box / general-merchandise: Target, Walmart, Amazon, IKEA…
    "other",              # income, person-to-person transfers, everything else
    "credit card payment",  # paying off a card from checking (its credit side too)
]

CATEGORIES_FILE = "categories.json"

# Payment-processor prefixes that sit in front of the real merchant name.
_PROCESSOR_PREFIX = re.compile(r"^(SQ \*|TST\*\s?|CTLP\*|SP \*?|PY \*|GDP\*)")


def normalize(description: str) -> str:
    """Reduce a raw bank description to a stable merchant key.

    Conservative: strips the noisy bits (dates, store numbers, transaction ids,
    state codes, processor prefixes) while keeping distinct merchants distinct.
    Validated on real Chase and Discover data — e.g. every "QFC #1234 ... MM/DD"
    collapses to "QFC", while "COSTCO GAS" and "COSTCO WHSE" stay correctly
    separate, and Chase/Discover descriptions of the same merchant collapse to
    the same key so tags are shared across institutions.
    """
    s = description.upper()
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s*\d{2}/\d{2}\s*$", "", s)   # trailing MM/DD date
    # Discover glues this suffix straight onto the state code ("...CITY
    # STAPPLE PAY ENDING IN 1234..."), so no leading-whitespace requirement.
    s = re.sub(r"APPLE PAY ENDING IN.*$", "", s)
    s = _PROCESSOR_PREFIX.sub("", s)            # processor prefix
    s = re.split(r"[#*^]", s)[0]                # cut at first #, * or ^
    s = re.split(r"\s\d{4,}", s)[0]             # cut before first run of 4+ digits
    s = re.sub(r"\s+[A-Z]{2}$", "", s)          # trailing 2-letter state code
    return re.sub(r"\s+", " ", s).strip()


def load_categories(path: str = CATEGORIES_FILE) -> dict[str, str]:
    """Load the saved merchant-key -> category map (empty if none yet)."""
    p = Path(path)
    if not p.exists():
        return {}
    with p.open() as f:
        return json.load(f)


def save_categories(mapping: dict[str, str], path: str = CATEGORIES_FILE) -> None:
    """Persist the merchant-key -> category map, sorted for readable diffs."""
    with Path(path).open("w") as f:
        json.dump(dict(sorted(mapping.items())), f, indent=2)
        f.write("\n")


def _prompt_for_category(key: str, raw_example: str, count: int) -> str:
    """Interactively ask the user which category a new merchant key belongs to."""
    print()
    print(f"  New merchant: {key}")
    print(f"    e.g. \"{raw_example}\"")
    print(f"    ({count} transaction{'s' if count != 1 else ''} in this data share this merchant)")
    options = "  ".join(f"[{i + 1}] {c}" for i, c in enumerate(CATEGORIES))
    while True:
        choice = input(f"    Category?  {options}\n    > ").strip().lower()
        if choice in CATEGORIES:
            return choice
        if choice.isdigit() and 1 <= int(choice) <= len(CATEGORIES):
            return CATEGORIES[int(choice) - 1]
        print("    Please enter a number or category name from the list.")


def categorize(
    df: pd.DataFrame,
    path: str = CATEGORIES_FILE,
    retag: str | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Assign a category to every transaction in ``df``.

    Adds two columns: ``merchant`` (the normalized key) and ``category``. Prompts
    the user once per never-before-seen merchant and saves new tags immediately.
    If ``retag`` is given (a merchant key), that mapping is cleared first so it is
    asked again.

    Returns (df, stats) where stats counts auto/new tags for the run summary.
    """
    mapping = load_categories(path)
    df = df.copy()
    df["merchant"] = df["description"].map(normalize)

    if retag:
        key = normalize(retag)
        if key in mapping:
            del mapping[key]
            print(f"Cleared saved category for '{key}' — you'll be asked again.")
        else:
            print(f"No saved category for '{key}'.")

    stats = {"auto": 0, "new": 0}

    # One example raw description + count per unique merchant, so the prompt is
    # informative and each merchant is only ever asked about once.
    for key, group in df.groupby("merchant", sort=False):
        if key in mapping:
            stats["auto"] += len(group)
            continue
        example = group["description"].iloc[0]
        category = _prompt_for_category(key, example, len(group))
        mapping[key] = category
        save_categories(mapping, path)  # save immediately so progress is never lost
        stats["new"] += len(group)

    df["category"] = df["merchant"].map(mapping)
    return df, stats
