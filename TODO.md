# TODO

Roadmap to the end goal: upload transaction CSVs monthly from every institution
(currently Chase checking + Capital One credit card) and get a full breakdown of finances.
Roughly in dependency order.

## Up next

- [ ] **Check a real card refund** — does it carry the store's name on Capital
      One? Refund handling assumes it does; no real one has been seen yet.
- [ ] **Import the catch-up backlog** — August 2026 onward, from Chase,
      Capital One and Amex.
- [ ] **User-editable category list** — `CATEGORIES` is still hardcoded in
      `categorizer.py`, and `chart.CATEGORY_COLORS` is built from it at import, so adding
      a bucket needs a code edit. Needed for other people to use this without touching
      Python.
- [ ] **Drop the per-account chart sets?** — `charts/chase/`, `charts/capital one/` were a
      debugging aid; the GUI's account selector covers the same need.

## Done (already works)

- [x] **Amex verified against a real export** (the minimal Date, Description, Amount one).
- [x] **Capital One replaces Discover**: cards moved over in 2026, old Discover format removed.

- [x] **Amex support**: header signatures (`Card Member` and friends) plus an `Amex/`
      folder fallback for the minimal export that carries no identifying column;
      purchases sign-flipped at ingestion like Discover.
- [x] **Local browser GUI** (`app.py`, Streamlit — `streamlit run src/app.py`): sidebar CSV
      upload filed by institution, week/month/year summary tiles, both charts with
      breakdowns, period/account pickers, click-to-tag panel for new merchants, and a
      *Saved tags* editor. Shares `main.py`'s flow/period/week-count helpers so the
      browser and terminal can't disagree.
- [x] **Headless tagging API**: `pending_merchants` / `apply_tag` / `clear_tag` /
      `apply_categories` in `categorizer.py`; `categorize()` is now just the terminal
      front end over them.

- [x] **Generalizing merchant matching**: `normalize()` strips phone numbers / txn ids /
      ACH trailers; saved keys match by whole-word prefix (`IKEA` covers every IKEA
      variant); new merchants get a one-keypress "looks like X" suggestion that saves the
      shared prefix. Tag store migrated 100 → 79 keys with no category changes.
- [x] **Git repo** on GitHub (code only; statements, tags, charts are gitignored).

- [x] **Standardized CSV filenames**: the loader renames every download in place to
      `<Account>_<first-date>_<last-date>.csv` (idempotent; collisions get `_1`, `_2`, …),
      so raw bank export names never need manual cleanup.

- [x] **Dashboard UX**: `--period all` is the default — every run prints a week/month/year
      summary (spent / income / net each), the next ISO week to complete as an upload
      hint, and renders chart sets for all three periods (compact one-line output; a
      single `--period` gives detailed breakdowns).

- [x] **Calendar-aligned periods**: week = ISO 8601 Monday–Sunday (numbered), month/year =
      calendar; default shows the period containing the latest transaction (partial,
      honestly labeled); `--as-of` views the period containing any date. Rolling windows
      removed deliberately — they made runs incomparable and could sample a monthly bill
      0–2 times (rent was invisible in the rolling month).

- [x] **Per-account chart sets** (debugging aid — candidate for removal later): every run
      writes a full spending+income chart set per account (`charts/chase/`,
      `charts/discover/`) plus the combined `charts/total/`, each titled with its slice
      and its own covered date range. A `--account` filter flag remains unbuilt.

- [x] **Cross-account credit-card reconciliation** (final model: accrual): spending counts
      at swipe time on any account; `"credit card payment"` is an internal transfer ignored
      by the pie and by cash flow, so pie total == cash-flow "Total out" by definition.
      Income = checking inflows only (loader's `is_card` flag; card credits/refunds are
      never income). Chosen deliberately over the checking-only view so heavy card usage
      can't hide spending. `DISCOVER E-PAYMENT` is tagged `credit card payment` in
      `categories.json`.
- [x] **Discover credit-card support**: header-based format detection, amounts flipped to
      the canonical sign convention, de-dup safe without a Balance column, merchant keys
      shared with Chase (`QFC` etc. reuse existing tags).
- [x] Chase checking pipeline: drop CSVs in `statements/`, overlapping downloads de-duped.
- [x] Manual, remembered categorization (`categories.json`, `--retag`).
- [x] Rolling week/month/year windows with `--as-of` anchoring.
- [x] Spending-by-category donut chart (`spending_<period>.png`).
- [x] Income-by-source donut chart (`income_<period>.png`), P2P services collapsed.
- [x] Terminal cash-flow summary (total in / out / net) per window.
