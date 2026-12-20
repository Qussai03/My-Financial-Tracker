# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local tool — terminal (`main.py`) or browser GUI (`app.py`, Streamlit) — that turns Chase
**checking**, Capital One and Amex **credit-card** CSV exports into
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
./.venv/bin/streamlit run app.py                        # browser GUI on localhost:8501
```

Run the tests with `./.venv/bin/python -m unittest discover tests`. Test data is always invented,
never real statements. Keep each case to only the rows that show it, and work out expected
numbers by hand; never paste in the app's output.

There is no linter. Also verify changes by running `main.py` against the sample
CSVs in `statements/` and inspecting the printed summary and the charts generated under
`charts/<account>/` and `charts/total/`.
To test the interactive tagging path non-interactively, pipe answers to stdin (numbers map
to the `CATEGORIES` list order), e.g. `printf '1\n5\n' | ./.venv/bin/python main.py ...`.
Verify the GUI headlessly with Streamlit's own harness — it runs the script and surfaces
exceptions and widget state without a browser:
`from streamlit.testing.v1 import AppTest; at = AppTest.from_file("app.py").run()`, then
inspect `at.exception`, `at.metric`, `at.button`, and drive widgets
(`at.selectbox(key="cat_QFC").set_value("groceries").run()`, then
`at.button(key="save_all_top").click().run()`). Point tests at a **copy** of the project when
they write tags — `categories.json` is real user data.
`app.py` only calls `render()` under `if __name__ == "__main__"`, so it can be imported: to
actually *look* at a GUI chart, build one of its Altair specs and
`.save("/tmp/x.png", ppi=120)` (needs `vl-convert-python`, installed in `.venv` as a dev
tool and deliberately **not** in `requirements.txt`), then read the image. Don't ship a
chart you haven't looked at.

## Architecture

One linear pipeline across three modules, driven by either of two front ends — `main.py`
(terminal) or `app.py` (Streamlit GUI). The front ends share every rule that was once a bug
(`main.flows`, `main.upload_status`, `main.period_bounds`, and all of `categorizer`), so they
can't disagree about the numbers; keep new logic in the shared modules, not in a front end:

```
statements/*.csv → loader.load_transactions() → categorizer.categorize() → window filter → chart.build_pie()        → charts/<slice>/spending_<period>.png
                                                                                         → chart.build_income_pie() → charts/<slice>/income_<period>.png
```

`main._render_chart_set()` runs that chart step once per account (`charts/chase/`,
`charts/capital one/`, …) and once combined (`charts/total/`); the per-account sets are a
debugging aid the user may drop later. Each chart titles itself with its slice label and
its slice's *own* covered date range.

Every run prints a **summary** — spent / income / net for the week, month, *and* year
containing the anchor, on the **accrual model** (`main._flows`): spending counts at swipe
time on any account, credit-card payments are ignored as internal transfers, income is
checking inflows only. It's followed by a **next-upload hint**
(`main.upload_status`) for each bank separately, in whole calendar months, though files may cover any date range. Keep
the count honest: the **current month is never counted** as missing, and neither is the newest
transaction's month. If that month stops before its last day it is *flagged* as possibly
partial, since the CSV can't say whether the download ended early. That comparison against "today" is the **only
place the app reads the system clock**; all charting/accounting stays data-anchored.
`--period all` (the default) then renders chart sets for all three periods with one line
per slice;
a single `--period` prints full category/source breakdowns instead.

- **`loader.py`** — recursively globs every CSV under the statements dir, parses each into a
  canonical frame (`date, description, amount, balance, source_file, account, is_card,
  on_card, is_outflow`),
  concats, and **de-dupes** on the fingerprint `date + description + amount + balance` plus a
  per-file occurrence index (so overlapping downloads collapse, but two genuinely identical
  same-day purchases in one file both survive — needed for Capital One, which has no Balance
  column). It also **renames each CSV in place** to the standard
  `<Account>_<Monday>_<Sunday>.csv` (`_rename_to_standard`; idempotent, collisions
  get a numeric suffix) so raw bank downloads never need manual renaming. Those dates are
  the **ISO week boundaries containing** the first and last transaction, not the
  transactions' own dates: downloads are made a whole week at a time, so a file whose rows
  run Mon–Thu still covers that entire Mon–Sun week. Naming it by transaction dates
  understated coverage and made weeks look partially missing.
  `_detect_format()` identifies the institution per file from its header signature
  (`_FORMATS`: "Posting Date" ⇒ Chase, "Card No." ⇒ Capital One, "Card Member" /
  "Appears On Your Statement As" / "Extended Details" ⇒ Amex — several per format because
  Amex's own exports vary in width; signatures must stay mutually exclusive), **normalizes
  the sign convention** (Amex's positive-=-purchase amounts are negated at
  ingestion so negative = money out holds everywhere downstream), and sets `is_card` (True
  for credit-card accounts). Amex also ships a minimal "Date, Description, Amount" export
  with no identifying header: `_FOLDER_HINTS` resolves it from the parent folder name
  (`statements/Amex/`), because guessing the sign wrong would turn every purchase into
  income. Column detection is alias-based/case-insensitive.
  `detect_account()` exposes header-only detection for filing a freshly uploaded file
  before it's loaded.
- **`categorizer.py`** — owns `normalize()` and the `CATEGORIES` list. `normalize()` reduces a
  raw bank description to a merchant key (strips dates, phone numbers, store numbers, txn ids,
  ACH `PPD/WEB ID` trailers, processor prefixes, state codes, apostrophes). Keys may still carry
  trailing city words — that's fine, because saved keys in `categories.json` match by
  **whole-word prefix** (`resolve()`, longest wins): a saved `IKEA` covers `IKEA SEATLE REST
  RENTON` and `AMAZON` covers `AMAZON.COM`, while `COSTCO GAS`/`COSTCO WHSE` stay distinct.
  Saved keys are therefore short canonical brand names, not raw normalized strings.
  Tagging is split so it works without a terminal: `pending_merchants()` lists uncovered
  merchants (each with an example, a count and any suggestion), `apply_tag()` records one
  answer (saving the shared prefix instead of the key when a suggestion is accepted),
  `clear_tag()` is the `--retag` primitive, and `apply_categories()` maps keys to tags,
  leaving `category` **None** for anything uncovered (never a guess — callers that sum by
  category must handle those rows). `categorize()` is just the terminal front end over those:
  it applies covered tags silently and **prompts interactively** for any uncovered key,
  saving each answer immediately, re-listing after each one. When a saved key shares a ≥4-char word prefix with the
  new one, the prompt shows a "looks like X" suggestion; pressing Enter saves the *shared
  prefix* as the key and `prune()`s now-redundant longer keys, so the store self-generalizes.
  No suggestion is offered when the saved keys under that prefix disagree on category
  (Costco: gas vs groceries) — accepting would wrongly generalize one to the whole brand.
- **`app.py`** — the browser front end (Streamlit), a sibling of `main.py`, not a layer over
  it: it imports `main` for the shared helpers (`period_bounds`, `flows`, `upload_status`,
  `PERIODS`) and calls `loader`/`categorizer`/`chart` directly. Uploads are filed into
  `statements/<Account>/` by `loader.detect_account()` (header-based; unrecognized formats go
  to `Unsorted/`), de-duplicated by (name, size) in `st.session_state` because Streamlit
  re-runs the whole script on every interaction, and `_load` is cached on a
  (path, mtime, size) signature of the statements tree so clicks don't re-read every CSV.
  **The tagging panel gates everything**: while any merchant is untagged, no summary or chart
  renders — the GUI equivalent of the terminal blocking on a prompt, and what keeps the
  pie-total invariant true (see below). Tags save on click via `categorizer.apply_tag` +
  `save_categories`, then `st.rerun()`.
  Charts are **drawn in the page** with Altair (already a Streamlit dependency — don't add a
  charting library), not embedded as PNGs: a donut plus a *Ranked bars* tab of the same
  numbers, both with hover tooltips, and a table underneath. The bars exist because a donut
  can't rank close values — with ~10 categories the small ones are unreadable slivers. The
  matplotlib PNGs are still written by `main.py`, and on demand from the GUI's "Save these as
  PNGs" button. Both renderers take their numbers from `chart.spending_breakdown` /
  `chart.income_breakdown`, so they cannot disagree.
- **`chart.py`** — owns the chart *data* (`spending_breakdown`, `income_breakdown`,
  `income_colors`/`income_colors_hex`, `CATEGORY_COLORS_HEX`), shared by both front ends, and
  renders the matplotlib PNGs via a shared `_render_donut()`. The **spending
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

- **Discover is no longer supported**: its cards moved to Capital One in 2026 (user's choice).
  Capital One exports have separate positive Debit and Credit columns instead of one signed Amount, so it needs no sign flip.
- **Transfers** (user's explicit choice): Venmo, Zelle and wires are tagged `"transfers"`. Sent, they
  are spending; received, they are income under a single "Transfers" source.
- **Amex descriptions are fixed-width**: 20 characters of name, then the city with no space
  between. The loader splits them; truncated names are Amex's, not a bug.
- **Refunds lower spending** (user's explicit choice) in the merchant's category, in the period
  they arrive; they are never income. A refund is an inflow on any card (`on_card`: credit, or
  Chase `DEBIT_CARD`) not tagged `"credit card payment"`. A
  category refunded more than it spent can't be drawn, so the pie omits it and a note says so.
- **Chase CSV quirk:** rows carry a trailing empty field (one more than the header). Without
  `index_col=False` (set in `loader._load_one`), pandas silently treats the first column as
  the index and shifts every column left. The resulting `ParserWarning` is expected and
  suppressed.
- **Never guess:** categorization only ever applies tags the user explicitly gave (exactly or via
  a saved prefix the user approved). Any uncovered merchant blocks — on an interactive prompt in
  the terminal, on the tagging panel in the GUI (which hides the summary and charts until the
  list is empty, since an untagged outflow counts as "spent" but belongs to no pie slice, which
  would silently break the invariant below). A suggestion is only a default the user must accept. Preserve this — do not auto-assign categories.
  Capital One exports ship their own `Category` column; it is deliberately ignored (user
  decision), not an untapped feature.
- **Accrual model** (user's explicit choice): spending counts the moment it happens on
  *any* account — a card swipe is money out right then, which is when the user wants to
  feel it. `"credit card payment"` is the one category treated as an internal transfer:
  ignored by the spending pie *and* by cash flow (both sides — the checking outflow and the
  card-side credit). Income = checking inflows only, minus debit card
  refunds (`on_card` powers both exclusions). **Invariant: the spending pie total plus any
  over-refunded categories equals the summary's "spent" for that period.**
- **Adding a category** is an edit to the `CATEGORIES` list in `categorizer.py`, plus a
  distinct color in `chart._META_COLORS` (tab10's ten colors are used up; a test checks this). Its
  position sets the number shown in the tagging prompt (append at the end to keep the user's
  muscle memory); its color is assigned by position via `tab10`, except the meta categories
  in `chart._META_COLORS` (greys). Existing `categories.json` tags remain valid.
- **Amounts:** negative = spending (outflow), positive = income — *after* loading; formats
  with the opposite convention (Amex) are sign-flipped at ingestion in `loader.py`, so
  downstream code can rely on it. `is_outflow` encodes this; the pies flip amounts to
  positive dollars. **Income is identified by sign**; the
  `"transfers"` tag only changes which source it's shown under.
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
