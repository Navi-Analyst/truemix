"""
load_data.py: read every CSV in a folder, detect which platform it came from,
rename its columns to the standard schema, and combine everything.

Output: (tables, report)
  tables["ads_daily"]        date, platform, campaign, spend, impressions, clicks, conversions, conv_value
  tables["site_daily"]       date, platform, sessions, users, transactions, revenue
  tables["marketing_events"] promotions etc. (optional; empty if none)
  tables["lift_tests"]       experiments (optional; empty if none)
  report                     one row per file saying how it was detected and any column surprises
A mapping's "kind" says which table its file feeds (see KINDS). A new kind of input
only needs a contract in schema.py, an entry in KINDS and a mapping file.

This step does NOT clean or fix anything. Duplicates, gaps, negative costs, etc.
are left in on purpose so checks.py can find and report them. One exception (2026-12-21, pulls.py):
when two exports overlap, the newest pull of each day wins (platforms restate recent days), and the
older rows are set aside and counted in the report; the same content under two file names is loaded once.

The platform mappings in config/mappings/ are shared by all clients.

Part of the Data Ops module. Column lists and folder paths come from src/core.

Run from the project folder:  python -m src.data_ops.load_data [client]
(client defaults to demo_ecommerce)
"""

import json
from pathlib import Path

import pandas as pd

from src.core.paths import PROJECT_ROOT, client_from_command_line, client_paths
from src.core.schema import columns as contract_columns
from src.data_ops import pulls, recent, units

MAPPINGS_DIR = PROJECT_ROOT / "config" / "mappings"
# mapping "kind" -> the standard table its files feed
KINDS = {"ads": "ads_daily", "site": "site_daily", "events": "marketing_events", "lift_tests": "lift_tests",
         "fx": "fx_rates"}
TEXT_COLUMNS = {"platform", "campaign", "event_type", "name", "test_id", "target", "method", "test_type",
                "from_currency", "to_currency", "account", "currency"}
KEEP_IF_MAPPED = ("account", "currency")   # optional extras an export may carry (pulls.py, units.py)


def _is_date(col):
    return col == "date" or col.endswith("_date")


def load_mappings(mappings_dir=MAPPINGS_DIR):
    """Read every mapping JSON file into a list of dictionaries."""
    return [json.loads(p.read_text()) for p in sorted(Path(mappings_dir).glob("*.json"))]


def detect_platform(file_path, columns, mappings):
    """
    Decide which platform a file belongs to.
    1) File name: does it contain a hint like 'google' or 'tiktok'?
    2) Column signature: if not, does it have all of a platform's expected columns?
    Returns (mapping, method) or (None, "unknown").
    """
    name = Path(file_path).name.lower()
    present = set(columns)
    required = lambda m: set(m["columns"]) - set(m.get("optional_columns", []))
    by_name = [m for m in mappings if any(hint in name for hint in m["file_name_hints"])]
    if by_name:
        # Several mappings for one platform (e.g. Google Ads' web export and its API export): the best column match
        best = max(by_name, key=lambda m: (required(m) <= present, len(set(m["columns"]) & present)))
        return best, "file name"

    for m in mappings:
        if required(m) <= present:          # optional columns (conversions, currency...) may be absent
            return m, "column signature"

    return None, "unknown"


def load_file(file_path, mapping):
    """Read one CSV and convert it to the standard schema for its kind."""
    date_cols = [src for src, std in mapping["columns"].items() if _is_date(std)]
    # Read date columns as text so formats like 20241125 aren't turned into numbers.
    raw = pd.read_csv(file_path, dtype={c: str for c in date_cols})

    expected = set(mapping["columns"])
    found = set(raw.columns)
    optional = set(mapping.get("optional_columns", []))   # may be absent or blank: not a problem
    missing = sorted(expected - found - optional)
    pull_col = pulls.pull_column(raw.columns)             # when the export was pulled (pulls.py), if it says
    extra = sorted(found - expected - {pull_col})

    df = raw.rename(columns=mapping["columns"])
    if "platform" not in df.columns:       # a file may name the platform per row (e.g. lift tests)
        df["platform"] = mapping["platform"]
    for col, value in mapping.get("constants", {}).items():   # e.g. event_type = "promotion"
        df[col] = value

    standard = contract_columns(KINDS[mapping["kind"]])
    for col in standard:          # a missing column becomes empty, and is reported
        if col not in df.columns:
            df[col] = None
    # An ad account keeps two accounts' same-named campaigns apart (pulls.py, checks.py); a currency column says
    # what the amounts are in (units.py). Both only when the export has them.
    keep = [c for c in KEEP_IF_MAPPED if c in df.columns and c not in standard and mapping["kind"] in ("ads", "site")]
    df = df[standard + keep].copy()
    for col in keep:
        df[col] = df[col].astype("string").str.strip()
    dates = [c for c in standard if _is_date(c)]
    if "test_type" in df.columns:      # "Holdout", "holdout ", "Budget change" -> holdout / budget_change
        df["test_type"] = (df["test_type"].astype("string").str.strip().str.lower()
                           .str.replace(r"[\s-]+", "_", regex=True).replace("", pd.NA))
    for col in dates:
        df[col] = pd.to_datetime(df[col], format=mapping["date_format"], errors="coerce")

    # Number columns must hold numbers, whatever the pandas version. A value that
    # can't be read as a number (e.g. "1,234" or "$12") becomes blank and is counted,
    # so the checks report it instead of crashing on it.
    # An EMPTY cell in a number column the file does have is counted too: left alone it
    # would later be added up as 0 (e.g. a "$0 revenue" day the models then try to explain).
    in_file = set(mapping["columns"][src] for src in (found & expected) - optional)
    bad_numbers, blanks = 0, []
    for col in (c for c in standard if c not in TEXT_COLUMNS and not _is_date(c)):
        if col in in_file and df[col].isna().sum():
            blanks.append(f"{col} ({int(df[col].isna().sum())})")
        as_number = pd.to_numeric(df[col], errors="coerce").astype(float)
        bad_numbers += int((as_number.isna() & df[col].notna()).sum())
        if as_number.notna().all() and (as_number % 1 == 0).all():
            as_number = as_number.astype("int64")         # keep counts like clicks as whole numbers
        df[col] = as_number

    df, unit_notes, unit_warnings = units.divide(df, mapping, found)
    info = {
        "units": "; ".join(unit_notes), "unit_warnings": "; ".join(unit_warnings),
        "rows": len(df),
        "first_date": df[dates[0]].min(),
        "last_date": df[dates[-1]].max(),
        "bad_dates": int(df[dates].isna().sum().sum()),
        "bad_numbers": bad_numbers,
        "blank_numbers": ", ".join(blanks),
        "missing_columns": ", ".join(missing),
        "extra_columns": ", ".join(extra),
        "pulled_in_file": pulls.time_in_file(raw[pull_col]) if pull_col else None,
    }
    return df, info


def load_client(client, remember=False):
    """Load one client's data folder. Returns (tables, report); see the top of this file.
    remember=True (the refresh) stores each new file's first-seen time in data/_files.json (pulls.py).
    Amounts are converted into the client's reporting currency (settings.json "currency", default USD; units.py)."""
    from src.core.profiles import client_settings
    settings = client_settings(client)
    currency = str(settings.get("currency") or units.DEFAULT_CURRENCY).upper()
    return load_folder(client_paths(client)["data"], remember=remember, currency=currency,
                       tz=recent.time_zone(settings))


def load_folder(folder, mappings_dir=MAPPINGS_DIR, remember=False, extra_files=(), leave_out=(), given=None,
                currency=units.DEFAULT_CURRENCY, tz=None):
    """Load every CSV in the folder (plus `extra_files`, e.g. an upload being previewed; minus the file names in
    `leave_out`, e.g. the file it would replace). given = {file path: pull time typed in by the user}.
    currency: the reporting currency every amount is converted into (units.py).
    tz: the business's time zone, for days pulled before they ended (recent.py; default: this computer's zone).
    Returns (tables, report).
    Report columns per file: how it was detected, rows, dates, column surprises, when it was pulled and how
    that is known, and how many of its rows newer pulls replaced (rows_replaced, days_restated) or
    duplicated with the same numbers (rows_overlap)."""
    mappings = load_mappings(mappings_dir)
    parts = {kind: [] for kind in KINDS}
    report_rows = []
    register = pulls.read_register(folder)
    before, when, seen = dict(register), pulls.now(), {}

    files = [p for p in sorted(Path(folder).glob("*.csv")) if p.name not in leave_out] + list(map(Path, extra_files))
    detected = {f: detect_platform(f, pd.read_csv(f, nrows=0).columns.tolist(), mappings) for f in files}
    # Exchange rates first, so every other file can be converted as it is read (units.py)
    fx_parts = [load_file(f, m)[0] for f, (m, _) in detected.items() if m is not None and m["kind"] == "fx"]
    rates = units.rate_table(pd.concat(fx_parts, ignore_index=True) if fx_parts else None, currency)
    index = {}                                     # file path -> its row in the report
    for file_path in files:
        mapping, method = detected[file_path]

        row = {"file": file_path.name, "detected_by": method}
        if mapping is None:
            row.update(platform="?", kind="?", status="skipped: no matching mapping")
            report_rows.append(row)
            continue
        digest = pulls.content_hash(file_path)
        if digest in seen:                    # the same export saved twice under different names: load it once
            row.update(platform=mapping["platform"], kind=mapping["kind"],
                       status=f"skipped: same content as {seen[digest]}")
            report_rows.append(row)
            continue
        seen[digest] = file_path.name

        df, info = load_file(file_path, mapping)
        typed = (given or {}).get(str(file_path))
        view = {**register, digest: {"pulled_at": str(typed), "how": "user"}} if typed is not None else register
        pulled, how = pulls.pull_time(file_path.name, digest, info.pop("pulled_in_file"), info["last_date"],
                                      view, remember and typed is None, when)
        index[str(file_path)] = len(report_rows)
        table = KINDS[mapping["kind"]]
        if "currency" in df.columns:
            found_codes = sorted(units.clean_codes(df["currency"]).dropna().unique())
            df, problems = units.convert(df, table, rates, currency)
            info["currency"] = ", ".join(found_codes) + (f" → {currency}" if set(found_codes) - {currency} else "")
            info["currency_problems"] = " | ".join(units.describe(p, currency) for p in problems)
        elif table in units.AMOUNTS:
            info["currency"] = f"{currency} (assumed: no currency column)"
        parts[mapping["kind"]].append(df.assign(_file=str(file_path), _pulled_at=pulled))
        row.update(platform=mapping["platform"], kind=mapping["kind"], status="loaded", **info,
                   pulled_at=pulled, pulled_from=how, rows_overlap=0, rows_replaced=0, days_restated=0)
        report_rows.append(row)
    if remember and register != before:
        pulls.write_register(folder, register)

    report = pd.DataFrame(report_rows)
    tables, with_pulls = {}, {}
    for kind, table in KINDS.items():
        if not parts[kind]:
            tables[table] = pd.DataFrame(columns=contract_columns(table))
            continue
        df = pd.concat(parts[kind], ignore_index=True)
        if table in pulls.KEYS:                       # newest pull wins (pulls.py)
            df, aside = pulls.newest_pull_wins(df, table)
            for path, g in aside.groupby("_file"):
                at = index[path]
                report.loc[at, "rows_overlap"] = int((~g["restated"]).sum())
                report.loc[at, "rows_replaced"] = int(g["restated"].sum())
                report.loc[at, "days_restated"] = int(g.loc[g["restated"], "date"].nunique())
        with_pulls[table] = df
        tables[table] = df.drop(columns=["_file", "_pulled_at"]).reset_index(drop=True)
    tables["incomplete_days"] = recent.find(with_pulls.get("ads_daily"), with_pulls.get("site_daily"),
                                            tz or recent.time_zone({}))
    return tables, report


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 20)

    client = client_from_command_line()
    tables, report = load_client(client)
    ads, site = tables["ads_daily"], tables["site_daily"]

    print(f"\n=== Load report: {client} ===")
    print(report.to_string(index=False))

    print(f"\n=== Ads table: {len(ads):,} rows ===")
    print(ads.head())
    print("\nSpend by platform:")
    print(ads.groupby("platform")["spend"].sum().round(0))

    print(f"\n=== Site table: {len(site):,} rows ===")
    print(site.head())
    print(f"\nTotal ad spend: ${ads['spend'].sum():,.0f}   Total GA4 revenue: ${site['revenue'].sum():,.0f}")
