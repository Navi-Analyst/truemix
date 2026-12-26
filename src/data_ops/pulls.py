"""
pulls.py: which export is the newest, so a re-pulled ("restated") day replaces the old numbers.

Why: ad platforms keep correcting recent days for a while (late conversions, invalid clicks refunded),
so the same day can be exported twice with different numbers. Clients also upload overlapping files
(last month's export and this month's, both holding the last few days). Stacking them double counts.

The rule (Data reliability, phase 1, 2026-12-21): for each day x platform x campaign (x account, when the
export has one), the rows from the NEWEST pull are kept; rows from older pulls are set aside and counted:
  - "same numbers": an overlap that changes nothing;
  - "restated":     the newer pull has different numbers (the day was corrected).
Rows from the same file, or from files pulled at the same moment, are left alone: the duplicate check
(checks.py) and the approved fixes handle them exactly as before.

When was a file pulled? The first of:
  1. "in the file":     a pull-time column (e.g. "_pulled_at", "Pulled at", "Downloaded at");
  2. "entered by you":  a pull date typed in when the file was uploaded (Run page);
  3. "file name":       a date in the name (e.g. google_ads_2026-12-01.csv), if on or after the file's last day;
  4. "first seen":      when TrueMix first saw the file. Remembered, so loading again gives the same answer,
                        but flagged: an OLD backfill loaded today would wrongly beat newer data.
Remembered in data/_files.json, keyed by the file's CONTENT (line endings ignored), so renaming a file
changes nothing, and the same content under two names is loaded once ("same content as ...").

Part of the Data Ops module; only load_data.py, pipeline.py and the app's Run / Data preparation pages use it.
"""

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

REGISTER = "_files.json"
# Column names that hold the moment the export was pulled (compared in lower case, spaces trimmed)
PULL_COLUMNS = ("_pulled_at", "pulled_at", "pulled at", "pull time", "pull date", "downloaded at", "download time",
                "exported at", "export time", "report generated", "generated at")
HOW = {"file": "in the file", "user": "entered by you", "name": "file name", "first_seen": "first seen (a guess)"}
GUESSED = "first_seen"
# The numbers compared to tell a restatement from a plain overlap, per standard table
METRICS = {"ads_daily": ["spend", "impressions", "clicks", "conversions", "conv_value"],
           "site_daily": ["sessions", "users", "transactions", "revenue"]}
KEYS = {"ads_daily": ["date", "platform", "account", "campaign"], "site_daily": ["date", "platform"]}


def content_hash(data):
    """A short fingerprint of a file's content (bytes or a path), line endings ignored (Windows vs Linux)."""
    if not isinstance(data, (bytes, bytearray)):
        data = Path(data).read_bytes()
    return hashlib.sha256(bytes(data).replace(b"\r\n", b"\n")).hexdigest()[:16]


def now():
    """The current moment in UTC, without a time zone label (every pull time is stored this way)."""
    return pd.Timestamp.now(tz="UTC").tz_localize(None).floor("s")


def _local_zone():
    from datetime import datetime
    return datetime.now().astimezone().tzinfo


def to_local(t):
    """A stored (UTC) pull time as this computer's local time, for the screen."""
    return pd.Timestamp(t).tz_localize("UTC").tz_convert(_local_zone()).tz_localize(None)


def from_local(t):
    """A local time (e.g. the end of a day typed in on the Run page) as the stored UTC time."""
    return pd.Timestamp(t).tz_localize(_local_zone()).tz_convert("UTC").tz_localize(None)


def as_time(value):
    """Any readable time (text with or without a zone, a date) -> UTC without a zone label; None if unreadable."""
    t = pd.to_datetime(value, errors="coerce", utc=True)
    return None if pd.isna(t) else t.tz_localize(None)


def read_register(folder):
    path = Path(folder) / REGISTER
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (json.JSONDecodeError, OSError):
        return {}                         # a damaged register is rebuilt; pull times fall back to the rules above


def write_register(folder, register):
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / REGISTER).write_text(json.dumps(register, indent=1, sort_keys=True), encoding="utf-8")


def remember(folder, data, name, when, how):
    """Record a file's pull time (e.g. typed in on upload). `when` is anything as_time reads."""
    register = read_register(folder)
    register[content_hash(data)] = {"file": name, "pulled_at": str(as_time(when)), "how": how}
    write_register(folder, register)


def pull_column(columns):
    """The file's pull-time column, if it has one."""
    return next((c for c in columns if str(c).strip().lower() in PULL_COLUMNS), None)


def time_in_file(values):
    """The latest readable pull time in the column (a file is one pull; the latest is the safe choice)."""
    times = pd.to_datetime(pd.Series(values, dtype="object"), errors="coerce", utc=True, format="mixed")
    return None if times.isna().all() else times.max().tz_localize(None)


def time_in_name(name, last_date):
    """A date in the file name (2026-12-01, 2026_12_01 or 20261201) that is on or after the file's last day."""
    found = None
    for y, m, d in re.findall(r"(?<!\d)(20\d\d)[-_.]?(\d\d)[-_.]?(\d\d)(?!\d)", Path(name).stem):
        try:
            found = pd.Timestamp(int(y), int(m), int(d))
        except ValueError:
            continue
    if found is None or last_date is None or pd.isna(last_date) or found < pd.Timestamp(last_date).normalize():
        return None
    return from_local(found)              # the start of that day where the file was made (here), stored in UTC


def pull_time(name, digest, in_file, last_date, register, keep, when):
    """(pull time, how it is known) for one file; see the top of this file for the order.
    keep=True stores a first-seen guess in `register` so the next load gives the same answer."""
    entry = register.get(digest)
    if in_file is not None:
        return in_file, "file"
    if entry and entry.get("how") == "user":
        return as_time(entry["pulled_at"]), "user"
    from_name = time_in_name(name, last_date)
    if from_name is not None:
        return from_name, "name"
    if entry and as_time(entry.get("pulled_at")) is not None:
        return as_time(entry["pulled_at"]), entry.get("how", GUESSED)
    if keep:
        register[digest] = {"file": name, "pulled_at": str(when), "how": GUESSED}
    return when, GUESSED


def _same(a, b):
    """Row by row: are all numbers equal (to a cent)? Blank = blank counts as equal."""
    a, b = a.astype(float).to_numpy(), b.astype(float).to_numpy()
    return (np.isclose(a, b, rtol=0, atol=0.005) | (np.isnan(a) & np.isnan(b))).all(axis=1)


def newest_pull_wins(df, table):
    """Keep, for each key, only the rows of the newest pull. df carries _file and _pulled_at.
    Returns (kept, set_aside); set_aside has a `restated` column (True = the newer pull changed the numbers).
    Rows with an unreadable date are always kept (the checks report them)."""
    key = [c for c in KEYS[table] if c in df.columns]
    empty = df.iloc[0:0].assign(restated=pd.Series(dtype=bool))
    if df.empty or df["_file"].nunique() < 2:
        return df, empty
    dated = df["date"].notna()
    k = df[key].astype(str).fillna("").agg("|".join, axis=1)    # pandas 3 keeps blanks blank in astype(str)
    newest = df[dated].groupby(k[dated])["_pulled_at"].transform("max")
    keep = ~dated.copy()
    keep[dated] = df.loc[dated, "_pulled_at"] == newest
    kept, aside = df[keep], df[~keep].copy()
    if aside.empty:
        return kept, empty
    metrics = [c for c in METRICS[table] if c in df.columns]
    winners = kept[dated[keep]].assign(_k=k[keep & dated]).groupby("_k")[metrics].first()
    aside["restated"] = ~_same(aside[metrics], winners.loc[k[~keep]][metrics])
    return kept, aside


def guessed_and_matters(report):
    """Files whose pull time is only a guess AND that share a source with another file: there the guess decides
    which numbers win. (A single file per source never competes, so its guess is harmless.)"""
    if "pulled_from" not in report:
        return report.iloc[0:0]
    loaded = report[report["status"] == "loaded"]
    shared = loaded.groupby(["platform", "kind"])["file"].transform("count") > 1
    return loaded[shared & (loaded["pulled_from"] == GUESSED)]


def summary(report):
    """Totals for the screen from load_data's per-file report (missing columns count as 0)."""
    col = lambda c: pd.to_numeric(report[c], errors="coerce").fillna(0).astype(int) if c in report else pd.Series(0)
    loaded = report["status"].eq("loaded") if "status" in report else pd.Series(False)
    return {"files": int(loaded.sum()),
            "rows": int(col("rows")[loaded].sum()) if "rows" in report else 0,
            "copies_skipped": int(report["status"].astype(str).str.startswith("skipped: same content").sum())
            if "status" in report else 0,
            "overlap": int(col("rows_overlap").sum()), "replaced": int(col("rows_replaced").sum()),
            "days_restated": int(col("days_restated").sum()),
            "guessed": len(guessed_and_matters(report))}


def describe(s):
    """One plain sentence for the totals above."""
    parts = [f"{s['rows']:,} rows from {s['files']} file(s)"]
    if s["copies_skipped"]:
        parts.append(f"{s['copies_skipped']} file(s) skipped (same content as another)")
    if s["replaced"]:
        parts.append(f"{s['replaced']:,} row(s) replaced by a newer pull ({s['days_restated']:,} day(s) restated)")
    if s["overlap"]:
        parts.append(f"{s['overlap']:,} overlapping row(s) with the same numbers set aside")
    return "; ".join(parts) + "."
