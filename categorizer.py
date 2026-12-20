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
    "travel",         # flights, hotels, travel insurance, attractions
    "transfers",      # money to or from people: Venmo, Zelle, wires
]

CATEGORIES_FILE = "categories.json"

# Payment-processor prefixes that sit in front of the real merchant name.
_PROCESSOR_PREFIX = re.compile(r"^(SQ \*|TST\*\s?|CTLP\*|SP \*?|PY \*|GDP[*=]|UEP\*|PAR\*|MED\*|WL \*)")

# Phone numbers: 800-950-1292, 206-9230534, 2063985346.
_PHONE = re.compile(r"\b\d{3}-?\d{3}-?\d{4}\b")


def _is_id_token(tok: str) -> bool:
    """True for store numbers / transaction ids: "478", "M2967", "T-0637", "JPM99CJFG08Y".

    Short mixed tokens like "5TH" or "42ND" are kept — they're part of names.
    """
    if tok.isdigit():
        return True
    has_digit = any(c.isdigit() for c in tok)
    has_alpha = any(c.isalpha() for c in tok)
    return has_digit and has_alpha and len(tok) >= 5


def normalize(description: str) -> str:
    """Reduce a raw bank description to a stable merchant key.

    Strips the noisy bits (dates, phone numbers, store numbers, transaction ids,
    ACH "PPD/WEB ID" trailers, processor prefixes, state codes, apostrophes)
    while keeping distinct merchants distinct — "COSTCO GAS" and "COSTCO WHSE"
    stay separate. Keys still carry trailing location words ("IKEA SEATLE
    RENTON"); that's fine because saved keys match by word-prefix (see
    ``resolve``), so a saved "IKEA" covers every IKEA variant.
    """
    s = description.upper()
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\b(PPD|WEB) ID:.*$", "", s)      # ACH trailer
    s = re.sub(r"\s\d{2}/\d{2}.*$", "", s)        # MM/DD date and anything after
    s = re.sub(r"^APLPAY ", "", s)                 # Amex's Apple Pay marker
    s = _PROCESSOR_PREFIX.sub("", s)               # processor prefix
    s = re.split(r"[#*^]", s)[0]                   # cut at first #, * or ^
    s = _PHONE.sub(" ", s)
    s = re.split(r"\s\S*\d{4,}", s)[0]             # cut at first token with 4+ digits
    s = s.replace("'", "")
    toks = s.split()
    toks = toks[:1] + [t for t in toks[1:] if not _is_id_token(t)]
    s = " ".join(toks)
    s = re.sub(r"\s+[A-Z]{2}$", "", s)             # trailing 2-letter state code
    return re.sub(r"[^A-Z0-9]+$", "", s).strip()   # trailing punctuation ("BILT -")


def _at_boundary(key: str, n: int) -> bool:
    """True if position ``n`` of ``key`` is a word boundary (end, or non-alnum)."""
    return n == len(key) or not key[n].isalnum()


def resolve(key: str, mapping: dict[str, str]) -> str | None:
    """Return the saved key that covers ``key``, or None.

    A saved key covers ``key`` if it is a whole-word prefix of it: "IKEA" covers
    "IKEA SEATLE REST RENTON", "AMAZON" covers "AMAZON.COM", but "QFC" does not
    cover "QFCX". The longest covering key wins, so "COSTCO GAS" beats "COSTCO".
    """
    best = None
    for saved in mapping:
        if key.startswith(saved) and _at_boundary(key, len(saved)):
            if best is None or len(saved) > len(best):
                best = saved
    return best


def _common_prefix(a: str, b: str) -> str:
    """Longest whole-word prefix shared by ``a`` and ``b`` ("IKEA SEATLE" for the IKEA pair)."""
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    while n > 0 and not (_at_boundary(a, n) and _at_boundary(b, n)):
        n -= 1
    return re.sub(r"[^A-Z0-9]+$", "", a[:n])


def suggest(key: str, mapping: dict[str, str]) -> tuple[str, str] | None:
    """Find the saved key that looks like the same merchant as ``key``.

    Returns (saved_key, shared_prefix) for the saved key sharing the longest
    whole-word prefix with ``key`` (at least 4 letters/digits), else None. Only
    ever a *suggestion* shown in the prompt — nothing is applied without the user.

    No suggestion when the saved keys under that prefix disagree on category
    ("COSTCO GAS" = gas, "COSTCO WHSE" = groceries): the brand alone doesn't
    say which, and accepting would generalize one of them to the whole brand.
    Nor when all they share is a place: "SEATTLE MONORAIL" and "SEATTLE CITY
    LIGHT" are unrelated. A place is recognized by other saved keys ending in it
    ("ARTHURS SEATTLE"), since banks put the city last.
    """
    best = None
    for saved in mapping:
        cp = _common_prefix(key, saved)
        if sum(c.isalnum() for c in cp) >= 4 and (best is None or len(cp) > len(best[1])):
            best = (saved, cp)
    if best is not None:
        if any(saved.endswith(f" {best[1]}") for saved in mapping):
            return None
        under = {v for k, v in mapping.items()
                 if k.startswith(best[1]) and _at_boundary(k, len(best[1]))}
        if len(under) > 1:
            return None
    return best


def prune(mapping: dict[str, str]) -> dict[str, str]:
    """Drop saved keys made redundant by a shorter key with the same category."""
    out = dict(mapping)
    for key in sorted(mapping, key=len, reverse=True):
        rest = {k: v for k, v in out.items() if k != key}
        cover = resolve(key, rest)
        if cover is not None and rest[cover] == out[key]:
            del out[key]
    return out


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


def add_merchant_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``df`` with the normalized ``merchant`` key column added."""
    df = df.copy()
    df["merchant"] = df["description"].map(normalize)
    return df


def pending_merchants(
    df: pd.DataFrame, mapping: dict[str, str]
) -> list[dict[str, object]]:
    """List the merchants in ``df`` that no saved key covers yet.

    Each entry is ``{key, example, count, suggestion}``, where ``suggestion`` is
    ``{saved_key, prefix, category}`` when a saved key looks like the same
    merchant (see ``suggest``) or None. This is the headless half of the tagging
    step: the CLI feeds it to an input() prompt, the GUI to a form, and neither
    can tag anything the user didn't choose.

    Recompute it after each tag: accepting a suggestion saves a shared prefix,
    which can cover other merchants still on the list (that's the point — one
    answer can retire several rows).
    """
    if df.empty:
        return []
    keyed = df if "merchant" in df.columns else add_merchant_keys(df)
    out: list[dict[str, object]] = []
    for key, group in keyed.groupby("merchant", sort=False):
        if resolve(key, mapping) is not None:
            continue
        match = suggest(key, mapping)
        out.append(
            {
                "key": key,
                "example": group["description"].iloc[0],
                "count": len(group),
                "suggestion": (
                    {"saved_key": match[0], "prefix": match[1], "category": mapping[match[0]]}
                    if match
                    else None
                ),
            }
        )
    return sorted(out, key=lambda e: (-e["count"], e["key"]))


def apply_tag(
    mapping: dict[str, str],
    key: str,
    category: str,
    merge_prefix: str | None = None,
) -> dict[str, str]:
    """Return ``mapping`` with ``key`` tagged ``category``.

    ``merge_prefix`` is the shared prefix from a suggestion the user accepted:
    it's saved instead of ``key`` (so every merchant under that prefix matches)
    and now-redundant longer keys are pruned.
    """
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category '{category}'. Expected one of {CATEGORIES}.")
    out = dict(mapping)
    if merge_prefix:
        out[merge_prefix] = category
        return prune(out)
    out[key] = category
    return out


def clear_tag(mapping: dict[str, str], merchant: str) -> tuple[dict[str, str], str | None]:
    """Return (mapping without the key covering ``merchant``, that key or None)."""
    key = resolve(normalize(merchant), mapping)
    if key is None:
        return mapping, None
    out = dict(mapping)
    del out[key]
    return out, key


def apply_categories(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    """Add ``merchant`` and ``category`` columns, resolving each key to its tag.

    ``category`` is None for a merchant no saved key covers — never a guess.
    Callers that sum by category must handle (or exclude) those rows: an
    untagged outflow is real spending that no pie slice would show.
    """
    out = df if "merchant" in df.columns else add_merchant_keys(df)
    out = out.copy()
    out["category"] = [
        mapping[k] if (k := resolve(m, mapping)) is not None else None
        for m in out["merchant"]
    ]
    return out


def _prompt_for_category(
    key: str, raw_example: str, count: int, hint: tuple[str, str, str] | None
) -> str | None:
    """Ask which category a new merchant key belongs to.

    ``hint`` is (similar_saved_key, shared_prefix, its_category). When given,
    pressing Enter accepts it and returns None, meaning "same merchant — merge".
    """
    print()
    print(f"  New merchant: {key}")
    print(f"    e.g. \"{raw_example}\"")
    print(f"    ({count} transaction{'s' if count != 1 else ''} in this data share this merchant)")
    if hint:
        similar, prefix, cat = hint
        print(f"    Looks like {similar} ({cat}).")
        print(f"    [Enter] same merchant: tag {cat} and remember \"{prefix}\" for all {prefix}… merchants")
    options = "  ".join(f"[{i + 1}] {c}" for i, c in enumerate(CATEGORIES))
    while True:
        choice = input(f"    Category?  {options}\n    > ").strip().lower()
        if hint and choice == "":
            return None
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
    """Assign a category to every transaction in ``df``, prompting on the terminal.

    The interactive front end for ``pending_merchants`` / ``apply_tag``: adds the
    ``merchant`` and ``category`` columns, prompting once per uncovered merchant
    (with a "looks like X" suggestion where one applies) and saving each answer
    immediately. If ``retag`` is given, the saved key covering it is cleared
    first so it is asked again.

    Returns (df, stats) where stats counts auto/new tags for the run summary.
    """
    mapping = load_categories(path)
    df = add_merchant_keys(df)

    if retag:
        mapping, cleared = clear_tag(mapping, retag)
        if cleared is not None:
            save_categories(mapping, path)
            print(f"Cleared saved category for '{cleared}' — you'll be asked again.")
        else:
            print(f"No saved category for '{normalize(retag)}'.")

    stats = {"auto": 0, "new": 0}
    total = len(df)

    # Ask about one merchant at a time, re-listing after each answer: accepting a
    # suggestion can cover merchants that were still pending, retiring several
    # rows for one keypress.
    while (todo := pending_merchants(df, mapping)):
        entry = todo[0]
        hint = None
        if entry["suggestion"]:
            s = entry["suggestion"]
            hint = (s["saved_key"], s["prefix"], s["category"])
        category = _prompt_for_category(
            entry["key"], entry["example"], entry["count"], hint
        )
        merge_prefix = None
        if category is None:                 # accepted "same merchant"
            merge_prefix, category = hint[1], hint[2]
        mapping = apply_tag(mapping, entry["key"], category, merge_prefix)
        save_categories(mapping, path)  # save immediately so progress is never lost
        stats["new"] += entry["count"]

    stats["auto"] = total - stats["new"]
    df = apply_categories(df, mapping)
    return df, stats
