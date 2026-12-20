# Financial Tracker

A small local app that turns your bank CSV exports into a picture of where your money goes.
Use it in your **browser** or straight from the **terminal** — same numbers either way.

Drop your **Chase checking**, **Capital One** and **Amex** card exports into a folder, run one
command, and you get:

- a **spending pie chart** — your outflows broken down by category (groceries, rent, gas…)
- an **income pie chart** — your inflows broken down by source (employer, transfers…)
- a **summary** — spent / income / net for this week, this month, and this year
- a **hint telling you which dates to download next**, so weekly uploads never drift

It never guesses a category. The first time it sees a new merchant it asks you once, then
remembers your answer forever in `categories.json`.

Everything runs on your own machine. The browser version is served from your own computer
at `localhost`; nothing is uploaded anywhere, and the tool makes no network calls at all.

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
third-party libraries (pandas, matplotlib and Streamlit), and a virtual environment is a
private folder
that holds them for this project only, so nothing touches your system Python.

Run these two commands from inside the project folder:

```bash
python3 -m venv .venv                                    # create the environment
./.venv/bin/python -m pip install -r requirements.txt    # install the libraries into it
```

The first command makes a `.venv/` folder; the second fills it. Expect the install to take
a minute or two. You only ever do this once.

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
├── Capital One/
│   └── 2026-12-19_transaction_download.csv
└── Amex/
    └── activity.csv
```

(Uploading through the browser app does this filing for you — it reads each file's header,
works out which institution it came from, and puts it in the right folder.)

**Where to get the files:**

- **Chase** — log in → your checking account → *Download account activity* → choose a date
  range → format **CSV**.
- **Capital One** — open the card's transactions and download them as **CSV**. Discover cards
  that have moved to Capital One use this too; the old Discover export isn't supported.
- **Amex** — log in → *Statements & Activity* → *Download* → **CSV**. Either the plain or the
  detailed export works. If you pick the minimal one (just Date, Description, Amount), put it
  in a folder named `Amex/` so the tool knows purchases are positive in that file.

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
./.venv/bin/streamlit run app.py
```

Your browser opens on `http://localhost:8501` with the whole thing on one page: a drop zone
for new CSVs in the sidebar, the week/month/year summary as tiles, both charts, your
transactions and saved tags in their own tabs, and a panel for tagging new merchants with a click. Stop it with `Ctrl+C` in the terminal.

The charts are live, not pictures: hover any slice for its exact dollars and share, or switch
to **Ranked bars** to see every amount at once. **Save as images** writes PNG versions if you
want one to keep or share. To show only the bars, set `SHOW_DONUT = False` near the top of
`app.py`.

Pick a **Colour theme** in the sidebar; the app remembers it next time. Light or dark
follows your computer.

The page is served by your own computer. It is not on the internet, and no one else can
reach it.

### In the terminal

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
├── chase/      # just your checking account
├── capital one/   # just your credit card
└── total/      # everything combined  ← the one you usually want
```

## 6. All the options

| Command | What it does |
| --- | --- |
| `./.venv/bin/streamlit run app.py` | The browser app: upload CSVs, tag merchants by clicking, browse any period. |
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

## 7. Monthly routine

1. Run `./.venv/bin/python main.py` and read the **suggested download** after the summary.
2. Download that range from each of your banks.
3. Drop the files into `statements/` and run it again.
4. Answer any new-merchant prompts, read the summary, look at `charts/total/`.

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

`statements/`, `categories.json`, `charts/`, and `.venv/` are all in `.gitignore`. Your real
bank CSVs and your personal category tags are never committed and never leave your machine.

## 10. Troubleshooting

**"No transactions found in 'statements/'."**
The folder is empty, or the files aren't `.csv`. Check that your download actually saved as
CSV rather than PDF or Excel.

**"could not find column(s) for ['date', ...]"**
The CSV isn't in a layout the tool recognizes. It identifies Chase by a `Posting Date`
header, Capital One by `Card No.`, and Amex by `Card Member` — make sure you exported the
plain transaction activity, not a formatted statement. A file with none of those headers is
labeled by its folder name, and `Chase/` and `Amex/` folders are understood.

**"No transactions in this period — no charts drawn."**
Your data doesn't reach into the period being charted. Use `--as-of` with a date your data
actually covers.

**I picked the wrong category.**
In the browser app, open *Saved tags* at the bottom and edit or delete the row. In the
terminal, `./.venv/bin/python main.py --retag "MERCHANT NAME"` and answer again. Either way
you can also edit `categories.json` by hand — it's a plain merchant → category map.

**It keeps asking about the same shop under slightly different names.**
A saved tag covers every merchant whose name *starts* with its key, so `IKEA` covers
`IKEA SEATLE REST RENTON`. When a new merchant looks like one you've already tagged, both
front ends offer to treat them as the same merchant in one keypress, which saves the shared
prefix for next time. You can also shorten a key yourself in *Saved tags*.

**I want a category that doesn't exist.**
Add one line to the `CATEGORIES` list in `categorizer.py`. Append it at the end so the
numbers of the existing options don't shift. Everything already tagged stays valid.

---

## Project layout

```
app.py           # browser front end (Streamlit): upload, tag, summary, charts
main.py          # terminal front end: flags, printed summary, period/flow helpers
loader.py        # reads and merges the CSVs, de-dupes, normalizes the amount signs
categorizer.py   # merchant-name normalization, the category list, tagging
chart.py         # draws the two donut charts
themes.py        # the browser app's colour themes, and remembering your pick
requirements.txt # pandas + matplotlib + streamlit
TODO.md          # roadmap
```

Both front ends share the pieces that are easy to get wrong — the accrual model and the
missing-month count in `main.py`, merchant matching in `categorizer.py` — so the browser and
the terminal can never disagree about your money.

Run the tests with `./.venv/bin/python -m unittest discover tests`. To run them automatically
before every push, turn the hook on once: `git config core.hooksPath hooks`.

The tests don't cover how the charts look. To check that, run `main.py` against your statements and look at
the printed summary and the generated charts, and run the app with
`./.venv/bin/streamlit run app.py`.
