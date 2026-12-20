# Financial Tracker

A small local app that turns your bank CSV exports into a picture of where your money goes.
Use it in your **browser** or straight from the **terminal** — same numbers either way.

Drop your **Chase checking**, **Capital One** and **Amex** card exports into a folder, run one
command, and you get:

- a **spending pie chart** — your outflows broken down by category (groceries, rent, gas…)
- an **income pie chart** — your inflows broken down by source (employer, transfers…)
- a **summary** — spent / income / net for this week, this month, and this year
- a **hint telling you which months are missing** from each bank, and what to download next

It never guesses a category. The first time it sees a new merchant it asks you once, then
remembers your answer forever in `categories.json`.

Everything runs on your own machine, and your statements are never uploaded anywhere. The
browser version has two network defaults worth knowing about: see
[Your data stays yours](#9-your-data-stays-yours).

---

## 1. Prerequisites

You need **Python 3.11 or newer** and **git**.

Check what you have:

```bash
python3 --version
git --version
```

If Python is missing, install it from [python.org/downloads](https://www.python.org/downloads/)
(on macOS you can also use `brew install python`). If git is missing, macOS will offer to
install it the first time you run `git`; on Linux use your package manager.

## 2. Get the code

```bash
git clone git@github.com:Qussai03/My-Financial-Tracker.git financial-tracker
cd financial-tracker
```

(If you don't have SSH keys set up with GitHub, use the HTTPS URL instead:
`git clone https://github.com/Qussai03/My-Financial-Tracker.git financial-tracker`)

## 3. One-time setup: create the virtual environment

**This step is required — the program will not run without it.** The tool depends on three
third-party libraries (pandas, matplotlib and Streamlit), and a virtual environment is a
private folder that holds them for this project only, so nothing touches your system Python.

Run these two commands from inside the project folder:

```bash
python3 -m venv .venv                                    # create the environment
./.venv/bin/python -m pip install -r requirements.txt    # install the libraries into it
```

The first command makes a `.venv/` folder; the second fills it. Expect the install to take
a minute or two. You only ever do this once.

After that you never have to "activate" anything — every command in this README calls
`./.venv/bin/python`, which *is* the virtual environment's Python. That's also why plain
`python3 src/main.py` will fail with `ModuleNotFoundError: No module named 'pandas'`: it's using
your system Python, which doesn't have the libraries. Always use `./.venv/bin/python`, and run every command from
the project folder: that's where the app looks for your statements and saved categories.

`.venv/` is gitignored, so a fresh clone never comes with one — anyone cloning this repo
runs these two commands first.

> **Windows note:** use `py -m venv .venv` to create it, then `.venv\Scripts\python`
> everywhere this README says `./.venv/bin/python`.

## 4. Add your statements

Create a `statements/` folder in the project and put your CSV exports in it. Subfolders are
fine and encouraged:

```
statements/
├── Chase/
│   └── Chase1234_Activity_20260705.CSV
├── Capital One/
│   └── 2026-12-19_transaction_download.csv
└── Amex/
    └── activity.csv
```

(Uploading through the browser app does this filing for you — it reads each file's header,
works out which institution it came from, and puts it in the right folder. The exception is
Amex's minimal export, described below: put that one in `statements/Amex/` yourself.)

**Where to get the files:**

- **Chase** — log in → your checking account → *Download account activity* → choose a date
  range → format **CSV**.
- **Capital One** — open the card's transactions and download them as **CSV**. Discover cards
  that have moved to Capital One use this too; the old Discover export isn't supported.
- **Amex** — log in → *Statements & Activity* → *Download* → **CSV**. Either the plain or the
  detailed export works. If you pick the minimal one (just Date, Description, Amount), put it
  in a folder named `Amex/` so the tool knows purchases are positive in that file. Don't
  upload it through the browser app: it would land in `Unsorted/`, and your purchases would
  count as income.

You don't need to rename anything. On the first run the tool renames each file in place to
a uniform `<Account>_<Monday>_<Sunday>.csv`, so the folder stays readable:

```
Chase1234_Activity_20260705.CSV  →  Chase_2026-06-29_2026-07-05.csv
2026-12-19_transaction_download.csv  →  Capital One_2026-10-26_2026-11-15.csv
```

Those dates are the Monday before the file's first transaction and the Sunday after its last,
so a monthly file's name can reach a few days into the months around it. That affects only the
name, never the numbers.

You also don't need to be careful about date ranges. If two downloads overlap, the
duplicated transactions are detected and dropped automatically — so when in doubt, download
a wider range.

## 5. Run it

Two front ends, same pipeline and same numbers. Pick whichever you prefer.

### In your browser

```bash
./.venv/bin/streamlit run src/app.py
```

Your browser opens on `http://localhost:8501`. Stop the app with `Ctrl+C` in the terminal.

**First, tag your merchants.** If any are new, the page lists them before showing any numbers.
Pick a category for each and press **Save all**, or tag them one at a time. The summary and
charts appear once every merchant has a category.

**Then look around:**

- At the top, choose week, month or year, and a date inside the period you want. It starts on
  the month of your latest transaction. The tiles show spent, income and net for that period,
  always across all accounts.
- Below the tiles, choose one account or all of them for the three tabs:
  - **Breakdown**: spending and income charts. Hover a slice for its exact dollars and share, or
    switch to **Ranked bars** to see every amount at once. **Save as images** writes PNG versions.
  - **Transactions**: every transaction in the period. Filter by category, or sort by date or
    amount.
  - **Saved tags**: fix or delete any merchant's category.
- In the sidebar, add new CSVs, see which months are missing, and pick a **Colour theme**. The
  app remembers the theme next time. Light or dark follows your computer.

To show only the bars, set `SHOW_DONUT = False` near the top of `src/app.py`.

### In the terminal

```bash
./.venv/bin/python src/main.py
```

The first run will stop and ask you to categorize each merchant it hasn't seen:

```
  New merchant: QFC
    e.g. "QFC #1234 CITY ST 07/02"
    (4 transactions in this data share this merchant)
    Category?  [1] groceries  [2] dining  [3] rent  ...
    > 1
```

Type the number (or the category name) and press Enter. Each answer is saved immediately, so
if you quit halfway through, nothing you already answered is lost. Later runs only ask about
merchants that are genuinely new.

When tagging is done you get the summary and the charts:

```
Read 9 file(s) (Capital One: 3, Chase: 6), 214 transaction(s) after de-duplication.
Tagging: 208 auto-categorized from memory, 6 newly tagged.

Summary (as of 2026-07-11):
  Week 28, 2026    Jul 06 – Jul 12, 2026   spent $   xxx.xx   income $   xxx.xx   net +$xxx.xx
  July 2026        Jul 01 – Jul 31, 2026   spent $ x,xxx.xx   income $ x,xxx.xx   net +$xxx.xx
  2026             Jan 01 – Dec 31, 2026   spent $xx,xxx.xx   income $xx,xxx.xx   net +$x,xxx.xx

Capital One: no complete months missing.
Chase: no complete months missing. July 2026 stops on July 11, so get it again if that download ended early. Suggested download: 2026-07-01 to 2026-07-31.
August 2026 is still in progress.

--- Charts: Week 28, 2026 (2026-07-06 – 2026-07-12) ---
  Chase: spending -> charts/chase/spending_week.png; income -> charts/chase/income_week.png
  Capital One: spending -> charts/capital one/spending_week.png; no income
  total: spending -> charts/total/spending_week.png; income -> charts/total/income_week.png
```

The PNGs land under `charts/`. Open them however you like (`open charts/total/spending_month.png`
on macOS):

```
charts/
├── chase/         # just your checking account
├── capital one/   # just that card (Amex gets its own folder too)
└── total/         # everything combined  ← the one you usually want
```

## 6. All the options

| Command | What it does |
| --- | --- |
| `./.venv/bin/streamlit run src/app.py` | The browser app: upload CSVs, tag merchants by clicking, browse any period. |
| `./.venv/bin/python src/main.py` | The default. Summary plus chart sets for the week, month, and year — compact, one line per chart set. |
| `./.venv/bin/python src/main.py --period week` | Only the current week, with a **detailed** printed breakdown of every category and income source. |
| `./.venv/bin/python src/main.py --period month` | Same, for the calendar month. |
| `./.venv/bin/python src/main.py --period year` | Same, for the calendar year. |
| `./.venv/bin/python src/main.py --period month --as-of 2026-06-15` | Look at a **past** period — here, all of June 2026. Works with any period. |
| `./.venv/bin/python src/main.py --retag "QFC"` | You mis-tagged a merchant. This forgets its category and asks you again on this run. |
| `./.venv/bin/python src/main.py --dir ~/Downloads/statements` | Read CSVs from somewhere other than `statements/`. |
| `./.venv/bin/python src/main.py --help` | The full flag list. |

A few things worth knowing about the options:

- **`--period`** accepts `week`, `month`, `year`, or `all` (the default). Periods are
  calendar-aligned: a week is Monday–Sunday (ISO 8601), a month is a real calendar month.
  Picking a single period is what gets you the itemized text breakdown.
- **`--as-of`** takes a `YYYY-MM-DD` date and charts the period *containing* that date.
  Without it, the tool anchors on your most recent transaction — so the default view is
  "this period so far". A partial period is always labeled as partial; the charts show the
  true date range they cover, never a full month's worth of framing on half a month of data.
- **`--retag`** takes the merchant name as the tool displays it (`QFC`, not the full raw
  bank description).

## 7. Monthly routine

1. Read the **suggested download**: in the browser app's sidebar, or after the summary when you
   run `./.venv/bin/python src/main.py`.
2. Download that range from each of your banks.
3. Upload the files in the sidebar, or drop them into `statements/` and run it again.
4. Tag any new merchants, then read the summary and look at the charts.

Months are only a suggestion. A file can cover any range (a few days, a week, a month, several
years), and files from the same bank can overlap, because duplicates are removed.

Each bank gets its own line, based on its own newest transaction. The message counts only
*complete* missing months, never the one in progress. If your newest
month stops before its last day, the tool can't tell whether the download ended early or you
simply had no more transactions, so it says where the data stops and includes that month in
the suggested range.

## 8. How the numbers are counted

Worth reading once so the totals don't surprise you:

- **Spending counts when you swipe**, not when the card bill is paid. A restaurant charge on
  your Capital One card is money out that day.
- **Paying off your credit card is not spending.** It's an internal transfer between your own
  accounts, so it's excluded from both the pie and the cash-flow numbers — otherwise every
  purchase would be counted twice.
- **Refunds lower your spending**, in the category you tagged the store with, on the day the
  refund arrives. If a category gets back more than it spent in a period, it's left out of the
  pie and a note says by how much.
- **Income is checking inflows only**, not counting debit card refunds. Credits on a credit
  card are refunds or your own payments, never income.
- **Transfers** (Venmo, Zelle, wires) you *send* are spending. Ones you *receive* are income, shown
  as their own "Transfers" source so you can tell them from money you earned. This relies on
  tagging them `transfers`.

## 9. Your data stays yours

`statements/`, `categories.json`, `settings.json` (your colour theme), `charts/`, and `.venv/`
are all in `.gitignore`, so your real bank CSVs and category tags aren't committed. The terminal
version makes no network calls.

The browser version runs on Streamlit, which has two defaults to know about:

- **Other devices on your network can open the app** while it's running, if your firewall allows
  it. There is no password.
- **Streamlit collects its own usage statistics.** This is Streamlit's feature, not this app's.

To turn both off, start the app like this instead:

```bash
./.venv/bin/streamlit run src/app.py --server.address localhost --browser.gatherUsageStats false
```

## 10. Troubleshooting

**"No transactions found in 'statements/'."**
The folder is empty, or the files aren't `.csv`. Check that your download actually saved as
CSV rather than PDF or Excel.

**"Statements folder not found"**
Create a folder named `statements/` inside the project, then run it again.

**"could not find column(s) for ['date', ...]"**
The CSV isn't in a layout the tool recognizes. It identifies Chase by a `Posting Date`
header, Capital One by `Card No.`, and Amex by `Card Member` — make sure you exported the
plain transaction activity, not a formatted statement. A file with none of those headers is
labeled by its folder name, and `Chase/` and `Amex/` folders are understood.

**"No transactions in this period — no charts drawn."**
Your data doesn't reach into the period being charted. Use `--as-of` with a date your data
actually covers.

**I picked the wrong category.**
In the browser app, open the *Saved tags* tab, edit or delete the row, and press **Save tag
changes**. In the
terminal, `./.venv/bin/python src/main.py --retag "MERCHANT NAME"` and answer again. Either way
you can also edit `categories.json` by hand — it's a plain merchant → category map.

**It keeps asking about the same shop under slightly different names.**
A saved tag covers every merchant whose name *starts* with its key, so `IKEA` covers
`IKEA SEATLE REST RENTON`. When a new merchant looks like one you've already tagged, both
front ends offer to treat them as the same merchant in one keypress, which saves the shared
prefix for next time. You can also shorten a key yourself in *Saved tags*.

**I want a category that doesn't exist.**
Add one line to the `CATEGORIES` list in `src/categorizer.py`, at the end so the numbers of
the existing options don't shift. Then give it a colour of its own in `_META_COLORS` in `src/chart.py`.
Everything already tagged stays valid.

---

## Project layout

```
src/
  app.py         # browser front end (Streamlit): upload, tag, summary, charts
  main.py        # terminal front end: flags, printed summary, period/flow helpers
  loader.py      # reads and merges the CSVs, de-dupes, normalizes the amount signs
  categorizer.py # merchant-name normalization, the category list, tagging
  chart.py       # works out the chart numbers and draws the PNG charts
  themes.py      # the browser app's colour themes, and remembering your pick
tests/           # automated tests, using invented statements
.streamlit/      # the browser app's fonts and sizes
requirements.txt # pandas + matplotlib + streamlit
TODO.md          # roadmap
```

Both front ends share the pieces that are easy to get wrong — the accrual model and the
missing-month count in `main.py`, merchant matching in `categorizer.py` — so the browser and
the terminal can never disagree about your money.

Run the tests with `./.venv/bin/python -m unittest discover tests`.

The tests don't cover how the charts look. To check that, run `main.py` against your statements and look at
the printed summary and the generated charts, and run the app with
`./.venv/bin/streamlit run src/app.py`.
