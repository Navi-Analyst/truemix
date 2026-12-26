"""
run.py: the "Run" page, local mode only (2026-12-20; steps 1-3: setup check, new files, data issues, run everything).

For an analyst running TrueMix on their own PC (started with TrueMix.bat / python -m src.local):
  1. Setup check: is this PC ready to run every model? (libraries, Model 3 and Model 4 environments,
     disk space, memory, the client's data and any data issues waiting for a decision)
  2. Add new data files: CSV exports saved into the client's data folder after a preview (recognised as which
     platform, rows, dates); a file that replaces an older export for the same platform keeps a backup in
     data/_replaced/ (never loaded). Unrecognised or unreadable files are refused.
  3. Data issues waiting for you: the command-line review's questions as buttons (apply the fix / keep as is),
     saved exactly as the command line saves them (data_ops.fixes.save_decision).
  4. Run everything: the one-button refresh (python -m src.refresh) with live progress.

Safety (see src/local.py): the page exists only in local mode; it runs ONE fixed command with fixed options
(never anything typed in), for a client chosen from the existing client folders, one run at a time.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path

import pandas as pd
import streamlit as st

from src.app import style
from src.core.errors import UserError
from src.app.results_file import share_card
from src.core.paths import PROJECT_ROOT, client_paths, is_opened, list_clients

LOG_NAME = "last_run.log"
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
_RUNS = {}            # client -> {"proc": Popen, "log": Path, "started": time}; shared by every tab of this server


# ---------------------------------------------------------------- setup check (plain functions, tested)
def _pins(path):
    """{library: version} from a requirements file (lines like name==1.2.3)."""
    pins = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.split("#")[0].strip()
            if "==" in line and not line.startswith("-r"):
                name, version = line.split("==", 1)
                pins[name.strip().lower()] = version.strip()
    return pins


def _version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def setup_checks(client):
    """Is this PC ready? One row per check: check, status (ok / warn / fail), detail. Reads only; never imports
    a modelling library (it asks the installer's records instead)."""
    rows = []
    add = lambda check, status, detail: rows.append({"check": check, "status": status, "detail": detail})

    add("Only this PC can open TrueMix", "ok" if style.local_mode() else "fail",
        "Listening on this computer only (127.0.0.1)." if style.local_mode()
        else "Start TrueMix with TrueMix.bat (or python -m src.local) to switch on local mode.")

    v = sys.version_info
    add("Python", "ok" if (v.major, v.minor) == (3, 12) else "warn",
        f"Python {v.major}.{v.minor}.{v.micro}" + ("" if (v.major, v.minor) == (3, 12) else " (TrueMix is tested on 3.12)"))

    wrong = [f"{n} {_version(n) or 'missing'} (needs {p})" for n, p in _pins(PROJECT_ROOT / "requirements.txt").items()
             if _version(n) != p]
    add("App libraries", "fail" if wrong else "ok",
        "; ".join(wrong) + ". Fix: pip install -r requirements-dev.txt" if wrong else "All at the tested versions.")

    pin = _pins(PROJECT_ROOT / "requirements-models.txt").get("pymc-marketing")
    have = _version("pymc-marketing")
    add("Model 3 (PyMC-Marketing)", "ok" if have and have == pin else "warn",
        f"Installed ({have})." if have and have == pin else
        (f"Version {have}, tested with {pin}." if have else
         "Not installed: Models 1, 2 and 4 still run. To add it: pip install -r requirements-models.txt"))

    meridian = PROJECT_ROOT / ".venv-meridian" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    add("Model 4 (Google Meridian)", "ok" if meridian.exists() else "warn",
        "Its own environment (.venv-meridian) is ready." if meridian.exists() else
        "Not set up: the other models still run. Setup steps: CLAUDE.md, requirements-meridian.txt.")

    free = shutil.disk_usage(PROJECT_ROOT).free / 1e9
    add("Free disk space", "ok" if free >= 5 else "warn" if free >= 2 else "fail",
        f"{free:.0f} GB free" + ("" if free >= 5 else " (Models 3-4 need about 2-5 GB while they run)"))

    try:
        import psutil
        ram = psutil.virtual_memory().total / 1e9
        add("Memory", "ok" if ram >= 8 else "warn",
            f"{ram:.0f} GB" + ("" if ram >= 8 else " (Models 3-4 use up to about 1.5 GB each; 8 GB or more is comfortable)"))
    except ImportError:
        add("Memory", "warn", "Couldn't measure it (the psutil library isn't installed).")

    paths = client_paths(client)
    published = (paths["standard"] / "ads_daily.csv").exists() and (paths["standard"] / "site_daily.csv").exists()
    files = list(paths["data"].glob("*.csv")) + list(paths["data"].glob("*.xlsx"))
    add("Your data files", "ok" if files else "fail",
        f"{len(files)} file(s) in the client's data folder" + ("" if published else "; not cleaned and published yet")
        if files else "No files yet: put the platform exports in the client's data folder.")

    if files:
        try:
            from src.data_ops.fixes import pending
            waiting, _ = pending(client)
            add("Data issues", "ok" if not waiting else "warn",
                "Every issue has a decision." if not waiting else
                f"{len(waiting)} issue(s) wait for a decision (answer them below): "
                + ("until then the run keeps using the last approved data." if published else
                   "the first run needs them answered."))
        except Exception as problem:            # a reading problem is shown, not raised: the page must still open
            add("Data issues", "warn", f"Couldn't check: {str(problem).splitlines()[0]}")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- running (one fixed command, one at a time)
def refresh_command(client, what_if=True, force=False):
    """The only command this page runs: the one-button refresh, with fixed options."""
    if not SAFE_NAME.match(client) or client not in list_clients():
        raise ValueError(f"Unknown client: {client!r}")
    cmd = [sys.executable, "-u", "-m", "src.refresh", client]
    if not what_if:
        cmd.append("--no-what-if")
    if force:
        cmd.append("--force")
    return cmd


def running(client=None):
    """The run in progress (any client when client is None), or None."""
    for c, run in list(_RUNS.items()):
        if run["proc"].poll() is None and (client is None or c == client):
            return c, run
    return None


def start(client, what_if=True, force=False):
    """Start the refresh in the background; its output goes to results/last_run.log. One run at a time."""
    if running():
        raise RuntimeError("A run is already in progress.")
    cmd = refresh_command(client, what_if, force)
    log = client_paths(client)["results"] / LOG_NAME
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log, "w", encoding="utf-8")
    env = {**__import__("os").environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, cwd=PROJECT_ROOT, stdout=handle, stderr=subprocess.STDOUT, env=env)
    _RUNS[client] = {"proc": proc, "log": log, "started": time.time(), "handle": handle}
    return proc


def _tail(path, lines=25):
    try:
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return ""
    keep = [l for l in text if l.strip() and not l.startswith(("Sampling:", "NUTS[", "g++ not available"))]
    return "\n".join(keep[-lines:])


# ---------------------------------------------------------------- new data files (plain functions, tested)
BACKUP_DIR = "_replaced"          # inside the data folder; the loader reads only the folder's own *.csv files
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
KIND_NAMES = {"ads": "ad platform export", "site": "site analytics export", "events": "promotions calendar",
              "lift_tests": "lift tests"}


KIND_ORDER = {"site": 0, "ads": 1, "events": 2, "lift_tests": 3}
NEEDED = {"site": "Required (one file): your sales, the thing the models explain",
          "ads": "Required: each ad platform you use (one file each)", "events": "Optional, strongly recommended",
          "lift_tests": "Optional"}


def file_guide():
    """What files TrueMix expects, built from config/mappings/ (the same rules the loader recognises files by),
    so the instructions can't drift from what the loader does. One row per known source."""
    from src.data_ops.load_data import load_mappings
    example = datetime(2026, 11, 24)
    rows = []
    for m in sorted(load_mappings(), key=lambda m: (KIND_ORDER.get(m["kind"], 9), m["platform"])):
        optional = set(m.get("optional_columns", []))
        cols = [f"{c} (optional)" if c in optional else c for c in m["columns"]]
        rows.append({"Source": style.platform_name(m["platform"]),
                     "Needed?": NEEDED.get(m["kind"], "Optional"),
                     "File name contains": " or ".join(f"'{h}'" for h in m["file_name_hints"]),
                     "Column headers (exactly as written)": ", ".join(cols),
                     "Dates look like": example.strftime(m["date_format"]),
                     "Note": m.get("note", "")})
    return pd.DataFrame(rows)


FILE_RULES = """\
- **Each file holds one source for one business.** A file that mixes several brands or platforms isn't recognised.
- **CSV only** (in Excel: File > Save As > CSV UTF-8). The first row must be the column headers.
- **One row per day** (per campaign for ad platforms). Weekly or monthly exports aren't supported yet.
- **Name the file after its source**, e.g. `google_ads_2026-12.csv`, `ga4_export.csv`, `promotions.csv`. If the name
  doesn't say, TrueMix still recognises the file when its column headers match exactly.
- **Keep the platform's own column names**: don't rename or translate them (their order doesn't matter). Extra columns are fine
  (they're ignored and listed on Data health).
- **Numbers as plain numbers**: no currency signs or thousands separators (`1234.5`, not `$1,234.50`).
- **At least a year of history** for the models (two is better); new months can be added later as extra files.
- A source not listed below (e.g. Microsoft Ads, Shopify, a CRM) needs a mapping first: ask the analytics team.
"""


def clean_upload_name(name):
    """A safe file name for an upload: the bare name only, letters, digits, '.', '_' and '-', ending in .csv.
    Raises UserError for anything that isn't a CSV file."""
    base = re.split(r"[\\/]", str(name))[-1].strip()
    stem, dot, ext = base.rpartition(".")
    if not dot or ext.lower() != "csv":
        raise UserError(f"'{base}' isn't a CSV file. Save the export as CSV (in Excel: File > Save As > CSV) "
                        "and upload that.")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)
    stem = re.sub(r"\.{2,}", ".", stem).strip("._-")[:80]
    if not stem:
        raise UserError(f"'{base}' needs a name before .csv.")
    if stem.split(".")[0].upper() in WINDOWS_RESERVED:
        stem = f"file_{stem}"
    return f"{stem}.csv"


def _describe_file(path, mappings):
    """What the loader would make of one CSV: (mapping, how it was recognised, info) or a problem message."""
    from src.data_ops.load_data import detect_platform, load_file
    try:
        header = pd.read_csv(path, nrows=0).columns.tolist()
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, ValueError) as problem:
        return None, None, None, f"Can't be read as a CSV table ({str(problem).splitlines()[0]})."
    mapping, method = detect_platform(path, header, mappings)
    if mapping is None:
        return None, None, None, ("Not recognised: its name and columns don't match any platform TrueMix knows. "
                                  "Open 'What files TrueMix expects' above, or ask the analytics team to add a mapping.")
    try:
        _, info = load_file(path, mapping)
    except Exception as problem:
        return mapping, method, None, f"Recognised, but couldn't be read ({str(problem).splitlines()[0]})."
    if not info["rows"]:
        return mapping, method, info, "The file has no rows."
    if pd.isna(info["first_date"]):
        return mapping, method, info, "None of its dates could be read: check the date column wasn't reformatted."
    return mapping, method, info, ""


def _same_source(m1, m2):
    return m1 is not None and m2 is not None and (m1["platform"], m1["kind"]) == (m2["platform"], m2["kind"])


def _effect(client, path, pulled=None):
    """What adding this file would change, against the client's files already there (pulls.py: the newest pull
    of each day wins). A file with the same name would be replaced, so it is left out of the comparison."""
    from src.data_ops import pulls
    from src.data_ops.load_data import load_folder
    folder = client_paths(client)["data"]
    if not folder.is_dir():
        return {}
    _, report = load_folder(folder, extra_files=[path], leave_out=[path.name],
                            given={str(path): pulls.as_time(pulled)} if pulled is not None else None)
    mine, others = report.iloc[-1], report.iloc[:-1]
    if str(mine["status"]).startswith("skipped: same content"):
        return {"copy_of": mine["status"].split(" as ", 1)[1]}
    if mine.get("status") != "loaded":
        return {}
    num = lambda col, rows: int(pd.to_numeric(rows.get(col, pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
    text = lambda col: "" if pd.isna(mine.get(col)) else str(mine.get(col) or "")
    return {"pulled_at": mine["pulled_at"], "pulled_from": mine["pulled_from"],
            "currency": text("currency"), "currency_problems": text("currency_problems"),
            "units": text("units"), "unit_warnings": text("unit_warnings"),
            "restates_rows": num("rows_replaced", others), "restates_days": num("days_restated", others),
            "same_rows": num("rows_overlap", others), "older_rows": num("rows_replaced", report.iloc[-1:]),
            "older_days": num("days_restated", report.iloc[-1:]),
            "older_same": num("rows_overlap", report.iloc[-1:])}


def effect_notes(effect):
    """Plain sentences for the preview table."""
    from src.data_ops import pulls
    if not effect:
        return []
    if "copy_of" in effect:
        return [f"identical to {effect['copy_of']}, which is already there: nothing new"]
    when = pulls.to_local(effect["pulled_at"])
    how = {"file": "says the file", "user": "you entered", "name": "from its name"}.get(effect["pulled_from"])
    notes = [f"pulled {when:%d %b %Y}" + (f" ({how})" if how else " (no pull date in the file: counted as now)")]
    if effect["restates_days"]:
        notes.append(f"newer numbers for {effect['restates_days']:,} day(s) already loaded (it replaces "
                     f"{effect['restates_rows']:,} older row(s))")
    if effect["older_days"]:
        notes.append(f"{effect['older_days']:,} of its days are older than data already there: "
                     "the newer numbers stay")
    if effect.get("units"):
        notes.append(f"money in micros, divided: {effect['units']}")
    if "→" in effect.get("currency", ""):
        notes.append(f"converted {effect['currency']} at each day's rate")
    for problem in filter(None, effect.get("currency_problems", "").split(" | ")):
        notes.append(problem)
    if effect.get("unit_warnings"):
        notes.append(effect["unit_warnings"])
    same = effect["same_rows"] + effect["older_same"]
    if same:
        notes.append(f"{same:,} row(s) overlap with the same numbers (counted once)")
    return notes


def inspect_upload(client, name, data, pulled=None):
    """Preview one uploaded file before it is saved: what TrueMix recognises it as, its rows and dates,
    anything odd, the client's existing files for the same platform (with their dates), and what it would
    change: newer numbers for days already loaded, or older numbers that won't be used (`effect`).
    pulled: the pull date typed in for it, if any."""
    from src.data_ops.load_data import load_mappings
    out = {"name": name, "ok": False, "problem": "", "notes": [], "platform": "", "kind": "", "detected_by": "",
           "rows": 0, "first_date": None, "last_date": None, "same": [], "suggest": "add", "effect": {}}
    try:
        out["name"] = clean_upload_name(name)
    except UserError as problem:
        out["problem"] = str(problem)
        return out
    if not data:
        out["problem"] = "The file is empty."
        return out
    mappings = load_mappings()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / out["name"]
        path.write_bytes(data)
        mapping, method, info, problem = _describe_file(path, mappings)
        if not problem:
            out["effect"] = _effect(client, path, pulled)
    if mapping is not None:
        out.update(platform=mapping["platform"], kind=mapping["kind"], detected_by=method)
    if info:
        out.update(rows=int(info["rows"]), first_date=info["first_date"], last_date=info["last_date"])
        for key, words in (("bad_dates", "unreadable date(s)"), ("bad_numbers", "value(s) that aren't numbers")):
            if info[key]:
                out["notes"].append(f"{info[key]:,} {words}")
        if info["missing_columns"]:
            out["notes"].append(f"missing column(s): {info['missing_columns']}")
        if info["blank_numbers"]:
            out["notes"].append(f"blank numbers: {info['blank_numbers']}")
    if problem:
        out["problem"] = problem
        return out
    out["ok"] = True

    folder = client_paths(client)["data"]
    for existing in sorted(folder.glob("*.csv")) if folder.is_dir() else []:
        m, _, info_old, _ = _describe_file(existing, mappings)
        if _same_source(m, mapping):
            out["same"].append({"file": existing.name,
                                "first_date": info_old["first_date"] if info_old else None,
                                "last_date": info_old["last_date"] if info_old else None})
    # Replace an older export when the new one covers all its dates; otherwise add it alongside (e.g. a new month).
    for old in out["same"]:
        if old["file"] == out["name"] or (old["first_date"] is not None and old["last_date"] is not None
                                          and out["first_date"] <= old["first_date"]
                                          and out["last_date"] >= old["last_date"]):
            out["suggest"] = f"replace:{old['file']}"
            break
    return out


def _back_up(path):
    """Move a data file into data/_replaced/ with a time stamp (never deleted, never loaded)."""
    backups = path.parent / BACKUP_DIR
    backups.mkdir(exist_ok=True)
    target = backups / f"{path.stem}.{datetime.now():%Y%m%d-%H%M%S}{path.suffix}"
    n = 1
    while target.exists():
        target = backups / f"{path.stem}.{datetime.now():%Y%m%d-%H%M%S}-{n}{path.suffix}"
        n += 1
    shutil.move(str(path), str(target))
    return target


def save_upload(client, name, data, replace=None, pulled=None):
    """Save one checked upload into the client's data folder. replace = the name of an existing file it
    replaces (moved to data/_replaced/ first); a file with the same name is backed up the same way.
    pulled = the pull date typed in for it (remembered in data/_files.json, pulls.py); without one, the file's
    own pull time or the date in its name is used, else the moment it was saved (a guess, flagged).
    Returns {"saved": path, "backed_up": [paths]}."""
    if client not in list_clients() or not SAFE_NAME.match(client):
        raise UserError(f"No client called '{client}'.")
    name = clean_upload_name(name)
    folder = client_paths(client)["data"]
    folder.mkdir(parents=True, exist_ok=True)
    existing = {p.name: p for p in folder.glob("*.csv")}
    if replace is not None and replace not in existing:
        raise UserError(f"There is no file called '{replace}' in this client's data folder to replace.")
    backed_up = [_back_up(existing[f]) for f in dict.fromkeys(x for x in (replace, name) if x in existing)]
    target = folder / name
    target.write_bytes(data)
    from src.data_ops import pulls
    if pulled is not None:
        pulls.remember(folder, data, name, pulled, "user")
    elif pulls.content_hash(data) not in pulls.read_register(folder):
        pulls.remember(folder, data, name, pulls.now(), pulls.GUESSED)
    return {"saved": target, "backed_up": backed_up}


# ---------------------------------------------------------------- the page
GUESSED_PULL = "first_seen"        # data_ops.pulls.GUESSED (the page doesn't import Data Ops at load time)
PILL = {"ok": "pass", "warn": "warn", "fail": "fail"}          # style.pill's labels: All good / Needs a look / Needs fixes


def page():
    client = style.client_picker()
    style.header("Run", "Check this PC is ready, then run everything: data, models, advice and plans.", client)
    if not style.local_mode():
        st.info("The Run page works only when TrueMix is started on your own PC with TrueMix.bat.",
                icon=":material/lock:")
        return
    if is_opened(client):
        st.info("This is an opened results file (a read-only copy). To run the models, choose the client itself "
                "in Client (left).", icon=":material/lock:")
        return

    checks = setup_checks(client)
    blocked = (checks["status"] == "fail").any()
    with style.card("setup", "Is this PC ready?",
                    help="Read-only checks. Models 3 and 4 are optional: without them the other models still run."):
        table = pd.DataFrame({"Check": checks["check"], "Status": checks["status"].map(PILL), "Details": checks["detail"]})
        st.markdown(style.table(table, pills={"Status": style.pill}), unsafe_allow_html=True)

    _uploads(client, busy=bool(running()))
    _issues(client, busy=bool(running()))
    _promotion_questions(client, busy=bool(running()))
    _ready(client)

    with style.card("run", "Run everything",
                    help="Runs python -m src.refresh: approved data fixes, publishing, every model that isn't up to "
                         "date, the trust check and advice, the budget planner and the test plan. Models already up "
                         "to date are skipped, so a repeat run is quick."):
        busy = running()
        c1, c2 = st.columns(2)
        what_if = c1.checkbox("Include the 'what if' estimates (a few more minutes)", value=True,
                              disabled=bool(busy))
        force = c2.checkbox("Re-run every model, even if up to date", value=False, disabled=bool(busy))
        if busy and busy[0] != client:
            st.info(f"A run for {style.client_label(busy[0])} is in progress; one run at a time.", icon=":material/hourglass_top:")
        if st.button("Run everything", type="primary", icon=":material/play_arrow:", disabled=blocked or bool(busy)):
            start(client, what_if, force)
            st.rerun()
        if blocked:
            st.caption("Fix the items marked 'Needs fixes' above first.")
        _progress(client)

    if not running():
        share_card(client)


def _dates(first, last):
    if first is None or pd.isna(first):
        return ""
    return f"{pd.Timestamp(first):%d %b %Y} to {pd.Timestamp(last):%d %b %Y}"


def _uploads(client, busy=False):
    """Step 3 (2026-12-20): add new exports to this client's data folder, checked before they are saved."""
    state = st.session_state
    round_key = f"upload_round_{client}"
    state.setdefault(round_key, 0)
    with style.card("uploads", "Add new data files",
                    help="CSV exports only (ad platforms, GA4, promotions, lift tests), up to 200 MB each. Each file "
                         "is checked before it is saved: which platform it is, its rows and dates. A file that "
                         "replaces an older export is kept as a backup in the data folder's _replaced folder, "
                         "which TrueMix never reads. Nothing is used until you press 'Run everything'."):
        with st.expander("What files TrueMix expects (names, columns, dates)", icon=":material/rule:"):
            st.markdown(FILE_RULES)
            st.markdown(style.table(file_guide()), unsafe_allow_html=True)
        done = state.pop(f"upload_done_{client}", None)
        if done:
            st.success(done, icon=":material/check_circle:")
        files = st.file_uploader("CSV exports", type=["csv"], accept_multiple_files=True,
                                 key=f"upload_{client}_{state[round_key]}", disabled=busy,
                                 label_visibility="collapsed")
        if busy:
            st.caption("A run is in progress: add files when it has finished.")
        if not files:
            return
        from src.data_ops import pulls
        cache = state.setdefault("upload_previews", {})
        previews, typed = [], {}
        for f in files:
            day = state.get(f"upload_pulled_{client}_{f.file_id}")      # the optional pull date typed in below
            typed[f.file_id] = None if day is None else pulls.from_local(pd.Timestamp(day) + pd.Timedelta(hours=23, minutes=59))
            key = (client, f.file_id, typed[f.file_id])
            if key not in cache:
                cache[key] = inspect_upload(client, f.name, f.getvalue(), pulled=typed[f.file_id])
            previews.append((f, cache[key]))

        rows = []
        for f, p in previews:
            if p["ok"]:
                blocked = p["effect"].get("currency_problems") or p["effect"].get("unit_warnings")
                status = "pass" if not (p["notes"] or blocked) else "warn"
                what = f"{style.platform_name(p['platform'])} ({KIND_NAMES.get(p['kind'], p['kind'])})"
                notes = "; ".join(p["notes"] + effect_notes(p["effect"])) or f"Recognised by its {p['detected_by']}."
            else:
                status, what, notes = "fail", style.platform_name(p["platform"]) if p["platform"] else "?", p["problem"]
            rows.append({"File": f.name, "Status": status, "Recognised as": what,
                         "Rows": f"{p['rows']:,}" if p["rows"] else "", "Dates": _dates(p["first_date"], p["last_date"]),
                         "Notes": notes})
        st.markdown(style.table(pd.DataFrame(rows), pills={"Status": style.pill}), unsafe_allow_html=True)

        choices = {}
        for n, (f, p) in enumerate(previews):
            if not p["ok"]:
                continue
            if p["same"] and p["effect"].get("pulled_from") in (GUESSED_PULL, "user"):
                # Only where it matters: the client already has this source, and the file doesn't say when it was pulled
                st.date_input(f"**{f.name}**: when was it downloaded from {style.platform_name(p['platform'])}? "
                              "(optional; for an old export, so it doesn't replace newer numbers)",
                              value=None, max_value=datetime.now().date(), format="DD/MM/YYYY",
                              key=f"upload_pulled_{client}_{f.file_id}", disabled=busy)
            options = [f"replace:{o['file']}" for o in p["same"]]
            if not any(o["file"] == p["name"] for o in p["same"]):
                options.append("add")
            if options == ["add"]:
                choices[n] = None
                continue
            labels = {"add": "Add it alongside (for example a new month of data)"}
            for o in p["same"]:
                labels[f"replace:{o['file']}"] = (f"Replace {o['file']} ({_dates(o['first_date'], o['last_date'])}; "
                                                  "the old file is kept as a backup)")
            pick = st.radio(f"**{f.name}**: this client already has a {style.platform_name(p['platform'])} file",
                            options, index=options.index(p["suggest"]) if p["suggest"] in options else 0,
                            format_func=labels.get, key=f"upload_choice_{client}_{f.file_id}", disabled=busy)
            choices[n] = None if pick == "add" else pick.split(":", 1)[1]

        good = [n for n, (_, p) in enumerate(previews) if p["ok"]]
        refused = len(previews) - len(good)
        if refused:
            st.caption(f"{refused} file(s) can't be added (see Notes).")
        if not good:
            return
        label = f"Save {len(good)} file(s) to {style.client_label(client)}'s data"
        if st.button(label, type="primary", icon=":material/upload:", disabled=busy or not good, key="upload_save"):
            saved, backups = [], 0
            for n in good:
                f, p = previews[n]
                result = save_upload(client, f.name, f.getvalue(), replace=choices.get(n), pulled=typed[f.file_id])
                saved.append(result["saved"].name)
                backups += len(result["backed_up"])
            state[round_key] += 1
            state["upload_previews"] = {}
            state[f"upload_done_{client}"] = (
                f"Saved {', '.join(saved)}" + (f" ({backups} older file(s) kept as backups)" if backups else "")
                + ". Answer any new data issues below, then press 'Run everything'.")
            st.rerun()


ACTION_WORDS = {"answer n to keep it": "choose 'Keep as is'", "answer n": "choose 'Keep as is'"}


def decide(client, proposal, decision):
    """Save one decision exactly as the command-line review does (fix_rules.json + change_log.csv)."""
    from src.data_ops.fixes import load_rules, save_decision
    if decision not in ("approved", "rejected"):
        raise ValueError(decision)
    if decision == "approved" and proposal["action"] == "none":
        raise ValueError("This issue has no automatic fix to approve.")
    save_decision(client, load_rules(client), proposal, decision)


def _ready(client):
    """'Ready to model?' on the data as the next run would publish it (uploads + approved fixes), so a problem shows
    up right after an upload, not after the models have been waited for (data reliability phase 3)."""
    from src.app.data_health import ready_card
    from src.data_ops.checks import run_checks
    from src.data_ops.fixes import apply_all_fixes, load_rules, mark_kept
    from src.data_ops.load_data import load_client
    try:
        tables, report = load_client(client)
        fixed = apply_all_fixes(tables, load_rules(client))
        summary, _ = mark_kept(*run_checks(fixed, report), load_rules(client))
        from src.data_ops import promotions
        questions = promotions.summary_table(*promotions.open_questions(client, fixed))
        ready_card(client, fixed["ads_daily"], fixed["site_daily"], summary, key="run_ready",
                   incomplete=fixed.get("incomplete_days"), switch=True, questions=questions)
    except (UserError, ValueError, KeyError) as problem:
        st.caption(f"Readiness couldn't be checked yet ({str(problem).splitlines()[0]}).")


def _issues(client, busy=False):
    """Step 2 (2026-12-20): answer the data issues that wait for a person, here instead of the command line."""
    from src.data_ops.fixes import describe_fix, pending
    try:
        waiting, clear = pending(client)
    except Exception as problem:
        st.warning(f"Couldn't read this client's data files: {str(problem).splitlines()[0]}", icon=":material/warning:")
        return
    with style.card("issues", "Data issues waiting for you",
                    help="The same questions as the command-line review. Your answer is saved to this client's "
                         "decisions and change log, re-applied at every refresh, and used at the next 'Run everything'. "
                         "'Keep as is' means the data stay as they are (for example a real Black Friday push); "
                         "it's always allowed, so nothing blocks the models for ever."):
        if clear:
            st.caption(f"{clear} clear error(s) (identical duplicate rows) will be fixed automatically at the next run.")
        if not waiting:
            st.markdown("Nothing to answer: every issue has a decision.")
            return
        st.markdown(f"**{len(waiting)} issue(s)** need an answer before new data can be used.")
        if busy:
            st.caption("A run is in progress: answer these when it has finished.")
        for n, p in enumerate(waiting):
            where = " / ".join(x for x in (style.platform_name(p["platform"]) if p["platform"] else "",
                                           style.campaign_name(p["campaign"]) if p["campaign"] else "", p["date"]) if x)
            reason = p["reason"]
            for old, new in ACTION_WORDS.items():
                reason = reason.replace(old, new)
            with st.container(border=True, key=f"issue_{n}"):
                st.markdown(f"**{p['check']}** · {where}  \n{p['problem']}")
                st.markdown(f"**Suggested fix:** {describe_fix(p)}.  \n{reason}")
                c1, c2, _ = st.columns([1, 1, 3])
                if p["action"] != "none" and c1.button("Apply the fix", key=f"fix_{n}", type="primary",
                                                       icon=":material/check:", disabled=busy):
                    decide(client, p, "approved")
                    st.rerun()
                if c2.button("Keep as is", key=f"keep_{n}", icon=":material/do_not_disturb_on:", disabled=busy):
                    decide(client, p, "rejected")
                    st.rerun()


def answer_promotion(client, question, answer, discount=None, note=""):
    """Save one answer to "was this a promotion?" (data_ops/promotions.py: fix_rules.json + change_log.csv)."""
    from src.data_ops import promotions
    return promotions.save_answer(client, question, answer, discount, note)


def _promotion_questions(client, busy=False):
    """Roadmap 3d (2026-12-22): weeks that look like an unrecorded sale, or a recorded sale that didn't happen."""
    from src.data_ops import promotions
    try:
        waiting, not_sure = promotions.open_questions(client)
    except Exception as problem:
        st.caption(f"Promotion questions couldn't be checked yet ({str(problem).splitlines()[0]}).")
        return
    with style.card("promotions", "Was this a promotion?",
                    help="Weeks where sales jumped with no promotion recorded (or a recorded sale with no sales jump), "
                         "and, after the models have run, weeks no model explains. Answer from your own records: "
                         "TrueMix never decides on its own that a week was a promotion. Unanswered questions don't "
                         "block anything; the models then use your promotions file as it is. At most "
                         f"{promotions.MAX_QUESTIONS} questions at a time: the biggest are chosen, then shown by date."):
        if not waiting:
            st.markdown("Nothing to confirm: no week looks like an unrecorded sale."
                        + (f" ({len(not_sure)} answered 'not sure'.)" if not_sure else ""))
            return
        st.markdown(f"**{len(waiting)} week(s)** to confirm. Your answers are used at the next 'Run everything'.")
        if busy:
            st.caption("A run is in progress: answer these when it has finished.")
        heading = None
        for n, q in enumerate(waiting):
            title = (promotions.SERIES_HEADING if q["series"] and q["kind"] == "sale_no_jump"
                     else promotions.HEADINGS[q["kind"]])
            if title != heading:
                st.markdown(f"##### {title}")
                heading = title
            with st.container(border=True, key=f"promo_{n}"):
                st.markdown(f"**{q['question']}**")
                st.caption(q["why"])
                discount, note = None, ""
                codes = [c for c, _ in q["choices"]]
                if "promotion" in codes or "event" in codes:
                    c1, c2 = st.columns([1, 2])
                    if "promotion" in codes:
                        discount = c1.number_input("Discount, % off (if a promotion)", min_value=1.0, max_value=99.0,
                                                   value=None, step=1.0, key=f"promo_discount_{n}",
                                                   help="Leave blank to use your usual sale discount.")
                    note = c2.text_input("What happened? (optional)", key=f"promo_note_{n}", max_chars=200,
                                         placeholder=promotions.EVENT_HINT["down" if q["kind"] == "unexplained_down" else "up"])
                cols = st.columns(len(q["choices"]) + 1)
                for i, (code, label) in enumerate(q["choices"]):
                    if cols[i].button(label, key=f"promo_{code}_{n}", disabled=busy):   # all alike: no nudge
                        answer_promotion(client, q, code, discount, note)
                        st.rerun()


@st.fragment(run_every=2)
def _progress(client):
    """Live progress: the last lines of the run's output, refreshed every 2 seconds."""
    run = _RUNS.get(client)
    log = client_paths(client)["results"] / LOG_NAME
    if run is None and not log.exists():
        return
    code = run["proc"].poll() if run else "earlier"
    if run and code is None:
        minutes = (time.time() - run["started"]) / 60
        st.markdown(f"**Running** ({minutes:.0f} min so far; Models 3 and 4 take a few minutes each)…")
    elif code == 0:
        st.success("Done. Open **What to do**, **Budget planner** and **Experiments** for the new results.",
                   icon=":material/check_circle:")
    elif code == "earlier":
        st.caption("The last run's output:")
    else:
        st.error("The run stopped with a problem; the last lines below say why.", icon=":material/error:")
    if run and code is not None and not run["handle"].closed:
        run["handle"].close()
    if run and code is not None and not run.get("announced"):
        run["announced"] = True              # once: refresh the whole page so the button works again
        st.rerun(scope="app")
    st.code(_tail(log) or "(no output yet)", language=None)
