# Financial Tracker

A small terminal tool that turns your bank CSV exports into a picture of where your money
goes.

Drop your **Chase checking** and **Discover credit card** exports into a folder, run one
command, and you get:

- a **spending pie chart** — your outflows broken down by category (groceries, rent, gas…)
- an **income pie chart** — your inflows broken down by source (employer, Zelle, Venmo…)
- a **terminal summary** — spent / income / net for this week, this month, and this year
- a **hint telling you which dates to download next**, so weekly uploads never drift

It never guesses a category. The first time it sees a new merchant it asks you once, then
remembers your answer forever in `categories.json`.

Everything runs on your own machine. Nothing is uploaded anywhere, and the tool makes no
network calls at all.

---

## 1. Prerequisites

You need **Python 3.9 or newer** (3.11+ recommended) and **git**.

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

**This step is required — the program will not run without it.** The tool depends on two
third-party libraries (pandas and matplotlib), and a virtual environment is a private folder
that holds them for this project only, so nothing touches your system Python.

Run these two commands from inside the project folder:

```bash
python3 -m venv .venv                                    # create the environment
./.venv/bin/python -m pip install -r requirements.txt    # install pandas + matplotlib into it
```

The first command makes a `.venv/` folder; the second fills it. Expect the install to take
30–60 seconds. You only ever do this once.

After that you never have to "activate" anything — every command in this README calls
`./.venv/bin/python`, which *is* the virtual environment's Python. That's also why plain
`python3 main.py` will fail with `ModuleNotFoundError: No module named 'pandas'`: it's using
your system Python, which doesn't have the libraries. Always use `./.venv/bin/python`.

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
└── Discover/
    └── DFS-Search-20260718.csv
```

**Where to get the files:**

- **Chase** — log in → your checking account → *Download account activity* → choose a date
  range → format **CSV**.
- **Discover** — log in → *Statements* / *Activity* → *Download transactions* → choose a
  date range → format **CSV** (spreadsheet).

You don't need to rename anything. On the first run the tool renames each file in place to
a uniform `<Account>_<first-date>_<last-date>.csv`, so the folder stays readable.

You also don't need to be careful about date ranges. If two downloads overlap, the
duplicated transactions are detected and dropped automatically — so when in doubt, download
a wider range.

## 5. Run it

```bash
./.venv/bin/python main.py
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
Read 9 file(s) (Chase: 6, Discover: 3), 214 transaction(s) after de-duplication.
Tagging: 208 auto-categorized from memory, 6 newly tagged.

Summary (as of 2026-07-11):
  Week 28, 2026    Jul 06 – Jul 12, 2026   spent $   xxx.xx   income $   xxx.xx   net +$xxx.xx
  July 2026        Jul 01 – Jul 31, 2026   spent $ x,xxx.xx   income $ x,xxx.xx   net +$xxx.xx
  2026             Jan 01 – Dec 31, 2026   spent $xx,xxx.xx   income $xx,xxx.xx   net +$x,xxx.xx

Next week to complete: Week 29, 2026 (2026-07-13 – 2026-07-19)

--- Charts: Week 28, 2026 (2026-07-06 – 2026-07-12) ---
  Chase: spending -> charts/chase/spending_week.png; income -> charts/chase/income_week.png
  Discover: spending -> charts/discover/spending_week.png; no income
  total: spending -> charts/total/spending_week.png; income -> charts/total/income_week.png
```

The PNGs land under `charts/`. Open them however you like (`open charts/total/spending_month.png`
on macOS):

```
charts/
├── chase/      # just your checking account
├── discover/   # just your credit card
└── total/      # everything combined  ← the one you usually want
```

## 6. All the options

| Command | What it does |
| --- | --- |
| `./.venv/bin/python main.py` | The default. Summary plus chart sets for the week, month, and year — compact, one line per chart set. |
| `./.venv/bin/python main.py --period week` | Only the current week, with a **detailed** printed breakdown of every category and income source. |
| `./.venv/bin/python main.py --period month` | Same, for the calendar month. |
| `./.venv/bin/python main.py --period year` | Same, for the calendar year. |
| `./.venv/bin/python main.py --period month --as-of 2026-06-15` | Look at a **past** period — here, all of June 2026. Works with any period. |
| `./.venv/bin/python main.py --retag "QFC"` | You mis-tagged a merchant. This forgets its category and asks you again on this run. |
| `./.venv/bin/python main.py --dir ~/Downloads/statements` | Read CSVs from somewhere other than `statements/`. |
| `./.venv/bin/python main.py --help` | The full flag list. |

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

## 7. Weekly routine

1. Download the last week or two from Chase and Discover.
2. Drop the files into `statements/` (overlaps are fine).
3. `./.venv/bin/python main.py`
4. Answer any new-merchant prompts, read the summary, look at `charts/total/`.

The line at the end of the summary tells you exactly which dates to grab next time. If you
skip a few weeks it will say so and give you a single "download from this date" catch-up
date.

## 8. How the numbers are counted

Worth reading once so the totals don't surprise you:

- **Spending counts when you swipe**, not when the card bill is paid. A restaurant charge on
  your Discover card is money out that day.
- **Paying off your credit card is not spending.** It's an internal transfer between your own
  accounts, so it's excluded from both the pie and the cash-flow numbers — otherwise every
  purchase would be counted twice.
- **Income is checking inflows only.** Credits on a credit card are refunds or your own
  payments, never income.
- **Income is detected by the sign of the amount**, not by its category — so the income chart
  and cash-flow totals are correct even for merchants you haven't tagged yet.

## 9. Your data stays yours

`statements/`, `categories.json`, `charts/`, and `.venv/` are all in `.gitignore`. Your real
bank CSVs and your personal category tags are never committed and never leave your machine.

## 10. Troubleshooting

**"No transactions found in 'statements/'."**
The folder is empty, or the files aren't `.csv`. Check that your download actually saved as
CSV rather than PDF or Excel.

**"could not find column(s) for ['date', ...]"**
The CSV isn't in a layout the tool recognizes. It identifies Chase by a `Posting Date`
header and Discover by a `Trans. Date` header — make sure you exported the plain transaction
activity, not a formatted statement.

**"No transactions in this period — no charts drawn."**
Your data doesn't reach into the period being charted. Use `--as-of` with a date your data
actually covers.

**I picked the wrong category.**
`./.venv/bin/python main.py --retag "MERCHANT NAME"` and answer again. Or edit
`categories.json` directly — it's a plain merchant → category map.

**I want a category that doesn't exist.**
Add one line to the `CATEGORIES` list in `categorizer.py`. Append it at the end so the
numbers of the existing options don't shift. Everything already tagged stays valid.

---

## Project layout

```
main.py          # entry point: parses flags, prints the summary, drives the charting
loader.py        # reads and merges the CSVs, de-dupes, normalizes the amount signs
categorizer.py   # merchant-name normalization, the category list, the tagging prompt
chart.py         # draws the two donut charts
requirements.txt # pandas + matplotlib
TODO.md          # roadmap
```

There is no test suite. To verify a change, run `main.py` against your statements and look
at the printed summary and the generated charts.
