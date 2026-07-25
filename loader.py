"""Load, merge, and de-duplicate Chase transaction CSVs from a folder.

The folder is a drop-zone: any number of exported CSVs may live in it (including
per-year subfolders). We read them all, normalize the columns, and drop rows that
appear in more than one file because downloads overlapped.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pandas as pd

# Map our canonical column names to the header aliases banks actually use.
# Chase checking uses "Posting Date"; Discover uses "Trans. Date"/"Post Date"
# ("trans. date" is listed first so the purchase date wins over the posting
# date). Matching is case-insensitive (see _find_column).
COLUMN_ALIASES = {
    "date": ["posting date", "trans. date", "transaction date", "post date", "date"],
    "description": ["description", "merchant", "payee"],
    "amount": ["amount", "debit", "credit"],
    "balance": ["balance", "running balance"],
}


def find_csv_files(directory: str) -> list[Path]:
    """Return every .csv/.CSV file under ``directory``, searched recursively."""
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"Statements folder not found: {root}")
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() == ".csv")
    return files


def _find_column(columns: list[str], aliases: list[str]) -> str | None:
    """Find the first column whose lowercased name matches one of ``aliases``."""
    lowered = {c.lower().strip(): c for c in columns}
    for alias in aliases:
        if alias in lowered:
            return lowered[alias]
    return None


def _parse_dates(series: pd.Series) -> pd.Series:
    """Parse a date column. Chase uses MM/DD/YYYY; fall back to inference otherwise."""
    parsed = pd.to_datetime(series, format="%m/%d/%Y", errors="coerce")
    if parsed.isna().all():  # not the Chase format — let pandas infer
        parsed = pd.to_datetime(series, errors="coerce")
    return parsed


def _detect_format(columns: list[str], path: Path) -> tuple[str, int, bool]:
    """Identify which institution a CSV came from and its amount sign convention.

    Returns (account, sign, is_card). Detection is by header signature: Chase
    checking exports carry "Posting Date"; Discover card exports carry
    "Trans. Date". ``sign`` multiplies the amounts: Discover uses positive =
    purchase, so it gets -1 to restore the canonical convention (negative =
    money out). ``is_card`` marks credit-card accounts, whose flows are a lens
    on spending categories but not real money movement — cash in/out is
    centralized in checking. Unknown formats keep their sign and are labeled by
    their parent folder name.
    """
    lowered = {c.lower().strip() for c in columns}
    if "trans. date" in lowered:
        return "Discover", -1, True
    if "posting date" in lowered:
        return "Chase", 1, False
    return path.parent.name or "Unknown", 1, False


def _load_one(path: Path) -> pd.DataFrame:
    """Read a single CSV into a canonical DataFrame: date, description, amount, balance."""
    # index_col=False: Chase rows carry a trailing empty field (one more than the
    # header), which otherwise makes pandas treat the first column as the index and
    # silently shift every column left. The resulting length-mismatch warning is
    # expected (we're intentionally dropping that empty field), so silence it.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", pd.errors.ParserWarning)
        raw = pd.read_csv(path, dtype=str, keep_default_na=False, index_col=False)
    cols = list(raw.columns)

    date_col = _find_column(cols, COLUMN_ALIASES["date"])
    desc_col = _find_column(cols, COLUMN_ALIASES["description"])
    amount_col = _find_column(cols, COLUMN_ALIASES["amount"])
    balance_col = _find_column(cols, COLUMN_ALIASES["balance"])

    missing = [
        name
        for name, col in [("date", date_col), ("description", desc_col), ("amount", amount_col)]
        if col is None
    ]
    if missing:
        raise ValueError(
            f"{path.name}: could not find column(s) for {missing}. "
            f"Found headers: {cols}"
        )

    account, sign, is_card = _detect_format(cols, path)

    out = pd.DataFrame()
    out["date"] = _parse_dates(raw[date_col])
    out["description"] = raw[desc_col].str.strip()
    out["amount"] = pd.to_numeric(raw[amount_col], errors="coerce") * sign
    # Balance is used only as a de-dup signal; keep it as a string so blanks
    # from formats without a balance column don't break the fingerprint.
    out["balance"] = raw[balance_col].str.strip() if balance_col else ""
    out["source_file"] = path.name
    out["account"] = account
    out["is_card"] = is_card

    bad = out["date"].isna() | out["amount"].isna()
    if bad.any():
        out = out[~bad]
    return out


def _rename_to_standard(path: Path, frame: pd.DataFrame) -> Path:
    """Rename a CSV in place to the standard "<Account>_<Monday>_<Sunday>.csv".

    Bank downloads arrive with unhelpful names (ChaseNNNN_Activity_20260705.CSV,
    DFS-Search-20260718.csv); this gives every file a uniform, self-describing
    name — institution plus the period it covers — so the user never renames
    anything by hand.

    The dates are the **ISO week boundaries** containing the file's first and
    last transaction, not those transactions' own dates: downloads are made a
    whole week at a time, so a file whose rows happen to run Mon–Thu still
    covers that entire Mon–Sun week. Naming it by the transaction dates
    understated the coverage and made it look like days were missing. A file
    spanning several weeks gets the outer Monday and Sunday.

    No-op when the file is already named right or has no parseable rows; name
    collisions get a numeric suffix.
    """
    if frame.empty:
        return path
    account = frame["account"].iloc[0]
    first, last = frame["date"].min().normalize(), frame["date"].max().normalize()
    week_start = first - pd.Timedelta(days=first.dayofweek)          # back to Monday
    week_end = last + pd.Timedelta(days=6 - last.dayofweek)          # forward to Sunday
    standard = f"{account}_{week_start.date()}_{week_end.date()}"
    target = path.with_name(f"{standard}.csv")
    n = 1
    while True:
        if target == path:
            return path  # already standard-named (possibly with a suffix)
        if not target.exists():
            break
        target = path.with_name(f"{standard}_{n}.csv")
        n += 1
    path.rename(target)
    print(f"Renamed {path.name} -> {target.name}")
    return target


def load_transactions(directory: str) -> tuple[pd.DataFrame, int]:
    """Load and merge every CSV in ``directory``.

    Returns (dataframe, n_files_read). The frame has columns:
    date (datetime), description (str), amount (float, negative = money out),
    balance (str), source_file (str), account (str, e.g. "Chase"/"Discover"),
    is_card (bool, True for credit-card accounts), and is_outflow (bool, True
    when money left the account).
    Duplicate rows from overlapping downloads are dropped.
    """
    files = find_csv_files(directory)
    if not files:
        return pd.DataFrame(
            columns=[
                "date", "description", "amount", "balance",
                "source_file", "account", "is_card", "is_outflow",
            ]
        ), 0

    frames = []
    for path in files:
        frame = _load_one(path)
        renamed = _rename_to_standard(path, frame)
        frame["source_file"] = renamed.name
        frames.append(frame)
    merged = pd.concat(frames, ignore_index=True)

    # Fingerprint a transaction by its content, not its file, so overlapping
    # downloads collapse. Formats without a Balance column (Discover) can have
    # two legitimately identical rows — e.g. the same purchase twice in one day —
    # so de-dup on fingerprint + occurrence index within each file: the Nth copy
    # in one file matches the Nth copy in an overlapping file, while real
    # same-file duplicates survive.
    fingerprint = ["date", "description", "amount", "balance"]
    merged["_occ"] = merged.groupby(fingerprint + ["source_file"]).cumcount()
    merged = (
        merged.drop_duplicates(subset=fingerprint + ["_occ"])
        .drop(columns="_occ")
        .reset_index(drop=True)
    )

    merged["is_outflow"] = merged["amount"] < 0
    merged = merged.sort_values("date").reset_index(drop=True)
    return merged, len(files)
