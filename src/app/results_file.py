"""
results_file.py: carry one client's dashboard from the analyst's PC to the online app, privately.

On the PC (Run page): "Download results file" packs the client's folder into one zip: the cleaned tables
(standard/), the results (results/*.csv), the settings, the fix decisions and change log, and the raw exports
(data/, so Data health and Data preparation work too). Never included: the model posteriors (models/, large),
replaced exports (data/_replaced/), the run log and the visual-check HTML pages.

In the app (page "Open a results file"): the zip is checked (a TrueMix results file, only the expected kinds of
file, nothing outside its own folder, size limits) and unpacked into clients/_opened_<random>/, a private copy.
Only the browser visit that opened it sees it in the client picker (core.paths.list_clients hides "_" folders);
another visitor can't pick it, even with its name in a link. It is deleted when the user closes it, or
automatically after KEEP_HOURS without being looked at (and whenever the server restarts on Streamlit Cloud).
Nothing is written to GitHub: clients/* other than the demo is git-ignored.
"""

import io
import json
import secrets
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

import streamlit as st

from src.app import style
from src.core.errors import UserError
import src.core.paths as paths
from src.core.paths import OPENED_MARKER, OPENED_PREFIX, client_paths, is_opened
from src.core.tables import data_version

KIND = "TrueMix results file"
FORMAT = 1                          # raise when the layout changes; an older app refuses a newer file
KEEP_HOURS = 2                      # an opened copy nobody has looked at for this long is removed
MAX_FILES = 500
MAX_BYTES = 400 * 1024 * 1024       # unpacked size limit (protects the server from oversized or "zip bomb" files)
TOP_FILES = {"settings.json", "fix_rules.json", "change_log.csv", "campaign_groups.json"}
FOLDERS = {"data", "standard", "results"}
NEEDED = ("standard/ads_daily.csv", "standard/site_daily.csv", "results/model_results.csv")
SESSION_KEY = "opened_client"


def allowed(name):
    """May this path be inside a results file? Only .csv / .json files, in the expected places."""
    if "\\" in name or ":" in name or name.startswith("/"):
        return False
    parts = PurePosixPath(name).parts
    if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return False
    if PurePosixPath(name).suffix.lower() not in (".csv", ".json"):
        return False
    if len(parts) == 1:
        return name in TOP_FILES
    if parts[0] not in FOLDERS:
        return False
    if parts[0] == "data":
        return "_replaced" not in parts
    return len(parts) == 2                        # standard/<table>.csv, results/<table>.csv


def build(client):
    """(zip bytes, file name) of one client's results file."""
    root = client_paths(client)["root"]
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and allowed(p.relative_to(root).as_posix())]
    names = [p.relative_to(root).as_posix() for p in files]
    missing = [n for n in NEEDED if n not in names]
    if missing:
        raise UserError("This client has no results to share yet (missing: " + ", ".join(missing) + "). "
                        "Run everything first.")
    made = datetime.now()
    manifest = {"kind": KIND, "format": FORMAT, "client": client, "name": style.client_label(client),
                "made": made.isoformat(timespec="seconds"), "data_version": data_version(client), "files": names}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        for path, name in zip(files, names):
            z.write(path, name)
    return buffer.getvalue(), f"TrueMix_{client}_{made:%Y-%m-%d}.zip"


def sweep(now=None):
    """Remove opened copies nobody has looked at for KEEP_HOURS."""
    now = now or time.time()
    for folder in paths.CLIENTS_DIR.glob(OPENED_PREFIX + "*"):
        marker = folder / OPENED_MARKER
        used = marker.stat().st_mtime if marker.exists() else folder.stat().st_mtime
        if now - used > KEEP_HOURS * 3600:
            shutil.rmtree(folder, ignore_errors=True)


def touch(client):
    """Mark an opened copy as in use (called on every page view)."""
    if is_opened(client):
        marker = paths.CLIENTS_DIR / client / OPENED_MARKER
        if marker.parent.is_dir():
            marker.touch()


def close(client):
    """Delete an opened copy now."""
    if is_opened(client) and (paths.CLIENTS_DIR / client).is_dir():
        shutil.rmtree(paths.CLIENTS_DIR / client, ignore_errors=True)


def _refuse(why):
    raise UserError(f"TrueMix can't open this file: {why}")


def open_file(data):
    """Check and unpack a results file into a new private folder. Returns {"client", "name", "made",
    "same_version"}; raises UserError (in plain English) for anything that isn't a sound TrueMix results file."""
    sweep()
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        _refuse("it isn't a TrueMix results file (not a .zip file). Make one on the Run page of TrueMix on the "
                "analyst's PC: Share the dashboard → Download results file.")
    with z:
        try:
            manifest = json.loads(z.read("manifest.json"))
        except (KeyError, ValueError):
            _refuse("it isn't a TrueMix results file (it has no TrueMix label inside).")
        if not isinstance(manifest, dict) or manifest.get("kind") != KIND:
            _refuse("it isn't a TrueMix results file.")
        if int(manifest.get("format", 0)) > FORMAT:
            _refuse("it was made by a newer version of TrueMix than this app. Update the app, then try again.")
        infos = [i for i in z.infolist() if not i.is_dir() and i.filename != "manifest.json"]
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
            _refuse("it is larger than a results file should be.")
        odd = [i.filename for i in infos if not allowed(i.filename)]
        if odd:
            _refuse(f"it contains files a results file never has ({', '.join(odd[:3])}).")
        names = {i.filename for i in infos}
        missing = [n for n in NEEDED if n not in names]
        if missing:
            _refuse(f"it is incomplete (missing {', '.join(missing)}).")

        client = OPENED_PREFIX + secrets.token_hex(8)       # unguessable; never shown in the client list to others
        folder = paths.CLIENTS_DIR / client
        folder.mkdir(parents=True)
        try:
            for info in infos:
                target = (folder / info.filename).resolve()
                if not target.is_relative_to(folder.resolve()):           # belt and braces: stay inside the folder
                    _refuse("it tries to write outside its own folder.")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))                         # read stops at the declared size
            (folder / OPENED_MARKER).touch()
        except (UserError, zipfile.BadZipFile, OSError) as problem:
            shutil.rmtree(folder, ignore_errors=True)
            if isinstance(problem, UserError):
                raise
            _refuse("part of it is damaged. Download it again from the analyst's PC.")
    settings = folder / "settings.json"
    if not settings.exists() and manifest.get("name"):                  # keep the client's name on screen
        settings.write_text(json.dumps({"display_name": manifest["name"]}))
    return {"client": client, "name": manifest.get("name") or "Opened results file", "made": manifest.get("made"),
            "same_version": data_version(client) == manifest.get("data_version")}


# ---------------------------------------------------------------- the pages' parts
def share_card(client):
    """Run page: make the results file for the online dashboard."""
    with style.card("share", "Share the dashboard",
                    help="Packs this client's cleaned data, results and settings into one .zip file. Open it in "
                         "the online TrueMix app (Data → Open a results file) to show the same dashboard in a "
                         "browser, without the modelling software. The model files themselves stay on this PC."):
        st.markdown("Make a **results file** for the online app: it shows the same dashboard anywhere, and the "
                    "heavy models stay on this PC. Treat the file like any confidential spreadsheet: it holds "
                    "this client's numbers.")
        if st.button("Prepare results file", key="share_prepare", icon=":material/inventory_2:"):
            st.session_state["share_file"] = (client, *build(client))
        ready = st.session_state.get("share_file")
        if ready and ready[0] == client:
            _, data, name = ready
            st.download_button(f"Download {name} ({len(data) / 1e6:.1f} MB)", data, file_name=name,
                               mime="application/zip", type="primary", icon=":material/download:",
                               key="share_download")


def page():
    style.header("Open a results file", "See a client's dashboard from a results file made on the analyst's PC.")
    opened = st.session_state.get(SESSION_KEY)
    if opened and (paths.CLIENTS_DIR / opened).is_dir():
        with style.card("open_now", "Open now"):
            st.markdown(f"**{style.client_label(opened)}** is open in this browser tab. Choose it in **Client** "
                        "(left) on any page.")
            if st.button("Close it and delete the copy", key="close_results", icon=":material/delete:"):
                close(opened)
                st.session_state.pop(SESSION_KEY, None)
                st.session_state.pop("client", None)
                st.rerun()

    with style.card("open", "Open a results file",
                    help="Only you see what you open here: it goes into a private copy for this browser tab, "
                         "deleted when you close it, after 2 hours unused, or when the app restarts. It is never "
                         "saved to GitHub or shown to other visitors."):
        st.markdown("The analyst makes the file in TrueMix on their PC (**Run → Share the dashboard**). Drop it "
                    "here to see every page for that client. Only you see it. It stays open while you move between "
                    "pages; refreshing the browser tab closes it, and the copy is deleted after 2 hours unused.")
        upload = st.file_uploader("Results file (.zip)", type=["zip"], key="results_upload")
        if upload is not None and st.button("Open it", type="primary", key="open_results",
                                            icon=":material/folder_open:"):
            info = open_file(upload.getvalue())
            if opened:
                close(opened)                                  # one opened file per tab
            st.session_state[SESSION_KEY] = info["client"]
            st.session_state["client"] = info["client"]
            made = f", made {datetime.fromisoformat(info['made']):%d %b %Y %H:%M}" if info.get("made") else ""
            st.success(f"Opened **{info['name']}**{made}. Open **Overview** (left) to start; switch back in "
                       "**Client** (left).", icon=":material/check_circle:")
            if not info["same_version"]:
                st.warning("This file was made with a different TrueMix version or business profile, so some "
                           "pages may say the results are out of date.", icon=":material/warning:")
