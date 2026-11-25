# TODO

Roadmap to the end goal: upload transaction CSVs weekly from every institution
(currently Chase checking + Discover credit card) and get a full breakdown of finances.
Roughly in dependency order.

## Up next

- [ ] **Amex credit-card support** — new card; add header detection + sign flip in
      `loader._detect_format()`. Verify against a real Amex CSV export.
- [ ] **Local browser GUI (Streamlit)** — upload CSVs, tag new merchants with buttons,
      interactive charts and summary. Runs on localhost; nothing leaves the machine.
- [ ] **Usable by other people** — each person runs it on their own machine with their
      own data; remove owner-specific assumptions, first-run setup, editable categories.

## Done (already works)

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
