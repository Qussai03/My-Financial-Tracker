# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A terminal tool that turns Chase **checking** and Discover **credit-card** CSV exports into
two pie charts — spending by user-defined category and income by source — plus a cash-flow
summary, all filtered to a rolling time window. All categorization is **manual and remembered** — the app never guesses
a category the user hasn't taught it.

The project roadmap / outstanding work lives in `TODO.md`.

## Commands

A virtualenv lives in `.venv/`. Use its interpreter directly (no activation needed):

```bash
./.venv/bin/python -m pip install -r requirements.txt   # one-time setup
./.venv/bin/python main.py                              # summary + charts for week, month, and year
./.venv/bin/python main.py --period month               # one period, with detailed breakdowns
./.venv/bin/python main.py --period month --as-of 2026-06-15  # view a past period (June)
./.venv/bin/python main.py --retag "QFC"                # clear one merchant's tag, re-ask
```

There is no test suite or linter. Verify changes by running `main.py` against the sample
CSVs in `statements/` and inspecting the printed summary and the charts generated under
`charts/<account>/` and `charts/total/`.
To test the interactive tagging path non-interactively, pipe answers to stdin (numbers map
to the `CATEGORIES` list order), e.g. `printf '1\n5\n' | ./.venv/bin/python main.py ...`.

## Architecture

One linear pipeline, orchestrated by `main.py`, across three modules:

```
statements/*.csv → loader.load_transactions() → categorizer.categorize() → window filter → chart.build_pie()        → charts/<slice>/spending_<period>.png
                                                                                         → chart.build_income_pie() → charts/<slice>/income_<period>.png
```

`main._render_chart_set()` runs that chart step once per account (`charts/chase/`,
`charts/discover/`, …) and once combined (`charts/total/`); the per-account sets are a
debugging aid the user may drop later. Each chart titles itself with its slice label and
its slice's *own* covered date range.

Every run prints a **summary** — spent / income / net for the week, month, *and* year
containing the anchor, on the **accrual model** (`main._flows`): spending counts at swipe
time on any account, credit-card payments are ignored as internal transfers, income is
checking inflows only. It's followed by a **next-upload hint**
(`main._print_next_uploads`), reported strictly in whole Monday–Sunday weeks with both
endpoints printed, since downloads are made a week at a time. Two rules keep the count
honest — both were bugs once, don't reintroduce them: the week containing the newest
transaction is **already downloaded** (starting from the day *after* it lands back inside
that same week whenever it isn't a Sunday, billing a week already in hand as missing), and
the **current in-progress week is never counted** as missing since it can't be completed
yet — it's mentioned on its own line. The backlog is what's left between those two,
escalating units with the gap (≤6 weeks listed individually, ≤12 months by month, then by
year) so it never floods the terminal. That comparison against "today" is the **only
place the app reads the system clock**; all charting/accounting stays data-anchored.
`--period all` (the default) then renders chart sets for all three periods with one line
per slice;
a single `--period` prints full category/source breakdowns instead.

- **`loader.py`** — recursively globs every CSV under the statements dir, parses each into a
  canonical frame (`date, description, amount, balance, source_file, account, is_card,
  is_outflow`),
  concats, and **de-dupes** on the fingerprint `date + description + amount + balance` plus a
  per-file occurrence index (so overlapping downloads collapse, but two genuinely identical
  same-day purchases in one file both survive — needed for Discover, which has no Balance
  column). It also **renames each CSV in place** to the standard
  `<Account>_<Monday>_<Sunday>.csv` (`_rename_to_standard`; idempotent, collisions
  get a numeric suffix) so raw bank downloads never need manual renaming. Those dates are
  the **ISO week boundaries containing** the first and last transaction, not the
  transactions' own dates: downloads are made a whole week at a time, so a file whose rows
  run Mon–Thu still covers that entire Mon–Sun week. Naming it by transaction dates
  understated coverage and made weeks look partially missing.
  `_detect_format()` identifies the institution per file from its header signature
  ("Posting Date" ⇒ Chase, "Trans. Date" ⇒ Discover), **normalizes the sign convention**
  (Discover's positive-=-purchase amounts are negated at ingestion so negative = money out
  holds everywhere downstream), and sets `is_card` (True for credit-card accounts). Column
  detection is alias-based/case-insensitive.
- **`categorizer.py`** — owns `normalize()` and the `CATEGORIES` list. `normalize()` reduces a
  raw bank description to a merchant key (strips dates, phone numbers, store numbers, txn ids,
  ACH `PPD/WEB ID` trailers, processor prefixes, state codes, apostrophes). Keys may still carry
  trailing city words — that's fine, because saved keys in `categories.json` match by
  **whole-word prefix** (`resolve()`, longest wins): a saved `IKEA` covers `IKEA SEATLE REST
  RENTON` and `AMAZON` covers `AMAZON.COM`, while `COSTCO GAS`/`COSTCO WHSE` stay distinct.
  Saved keys are therefore short canonical brand names, not raw normalized strings.
  `categorize()` applies covered tags silently and **prompts interactively** for any uncovered
  key, saving each answer immediately. When a saved key shares a ≥4-char word prefix with the
  new one, the prompt shows a "looks like X" suggestion; pressing Enter saves the *shared
  prefix* as the key and `prune()`s now-redundant longer keys, so the store self-generalizes.
  No suggestion is offered when the saved keys under that prefix disagree on category
  (Costco: gas vs groceries) — accepting would wrongly generalize one to the whole brand.
- **`chart.py`** — renders both donut pies via a shared `_render_donut()`. The **spending
  pie** (`build_pie`) sums outflows per category across all accounts and draws every
  category in `PIE_CATEGORIES` — `"other"` included (grey), only `"credit card payment"`
  excluded, since card purchases are already itemized on the pie and the payment is their
  settlement. Each category has a fixed color in `CATEGORY_COLORS` (tab10 by position;
  `_META_COLORS` overrides). The **income pie** (`build_income_pie`) groups inflows by
  source with no extra tagging, excluding card accounts entirely (`is_card`) — a card's
  inflows are payment credits or refunds, never income. Otherwise: sources come from the
  merchant key via `_income_source()`, which collapses P2P transfer services (Zelle, Venmo,
  Cash App, PayPal — `_TRANSFER_SOURCES`) into one slice per service, and the long tail past
  `_MAX_INCOME_SLICES` collapses into a grey "Other sources" slice.

## Key invariants & gotchas

- **Chase CSV quirk:** rows carry a trailing empty field (one more than the header). Without
  `index_col=False` (set in `loader._load_one`), pandas silently treats the first column as
  the index and shifts every column left. The resulting `ParserWarning` is expected and
  suppressed.
- **Never guess:** categorization only ever applies tags the user explicitly gave (exactly or via
  a saved prefix the user approved). Any uncovered merchant blocks on an interactive prompt; a
  suggestion is only a default the user must accept. Preserve this — do not auto-assign categories.
  Discover exports ship their own `Category` column; it is deliberately ignored (user
  decision), not an untapped feature.
- **Accrual model** (user's explicit choice): spending counts the moment it happens on
  *any* account — a card swipe is money out right then, which is when the user wants to
  feel it. `"credit card payment"` is the one category treated as an internal transfer:
  ignored by the spending pie *and* by cash flow (both sides — the checking outflow and the
  card-side credit). Income = checking inflows only (`is_card` powers that exclusion; card
  inflows are payment credits or refunds, never income). **Invariant: the spending pie
  total equals the summary's "spent" for that period by definition** — both are all
  outflows except `"credit card payment"`. Known simplification: a card *refund* is
  excluded from both directions, so a refund month slightly overstates "spent" (keeps the
  invariant, since the pie is gross too).
- **Adding a category** is a one-line edit to the `CATEGORIES` list in `categorizer.py`. Its
  position sets the number shown in the tagging prompt (append at the end to keep the user's
  muscle memory); its color is assigned by position via `tab10`, except the meta categories
  in `chart._META_COLORS` (greys). Existing `categories.json` tags remain valid.
- **Amounts:** negative = spending (outflow), positive = income — *after* loading; formats
  with the opposite convention (Discover) are sign-flipped at ingestion in `loader.py`, so
  downstream code can rely on it. `is_outflow` encodes this; the pies flip amounts to
  positive dollars. **Income is identified by sign, not by
  category** — the income pie and cash-flow numbers ignore `categories.json` entirely, so
  they are correct even before a merchant is tagged.
- **Periods are calendar-aligned** (`main._period_bounds`): week = ISO 8601 Monday–Sunday
  (labeled with its ISO week number and ISO year), month = calendar month, year = calendar
  year. The charted period is the one *containing* the anchor — the latest transaction, or
  `--as-of` — so the default view is the current period-so-far. Rolling windows were
  deliberately removed (they made periods incomparable and sampled monthly bills 0–2
  times); don't reintroduce them. All boundaries are local datetime math — no clock or
  network. The code deliberately reports the *true* covered date range rather than the
  period bounds — never implying a partial period is full. Keep that honesty when changing
  summary/chart text.
- `categories.json`, `.venv/`, `statements/`, and the `charts/` output tree are gitignored.
  `categories.json` is the user's real tag store — treat edits to it as user data, not
  disposable test output. The CSVs in `statements/` are real bank data and must never be
  committed.
