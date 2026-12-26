"""Results file (src/app/results_file.py): made on the analyst's PC, opened privately in the online app."""

import io
import json
import os
import shutil
import time
import zipfile

import pytest
from streamlit.testing.v1 import AppTest

import src.core.paths as paths
from src.app import results_file as rf
from src.core.errors import UserError


@pytest.fixture
def demo_with_results(demo_copy):
    """The demo copy plus the demo's saved results, settings and a file that must never be shared."""
    real = paths.PROJECT_ROOT / "clients" / "demo_ecommerce"
    out = paths.client_paths(demo_copy)
    for f in (real / "results").glob("*.csv"):
        shutil.copy(f, out["results"] / f.name)
    shutil.copy(real / "settings.json", out["root"] / "settings.json")
    (out["root"] / "models").mkdir()
    (out["root"] / "models" / "posterior.nc").write_bytes(b"big")            # model files stay on the PC
    (out["results"] / "visual_check_revenue.html").write_text("<html>")
    (out["results"] / "last_run.log").write_text("log")
    (out["data"] / "_replaced").mkdir()
    (out["data"] / "_replaced" / "old.csv").write_text("a,b")
    return demo_copy


def _zip(files, manifest=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        if manifest is not False:
            z.writestr("manifest.json", json.dumps(manifest or {"kind": rf.KIND, "format": 1}))
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


GOOD = {"standard/ads_daily.csv": "a", "standard/site_daily.csv": "a", "results/model_results.csv": "a"}


@pytest.mark.parametrize("name, ok", [
    ("standard/ads_daily.csv", True), ("results/model_results.csv", True), ("settings.json", True),
    ("data/meta_ads_export.csv", True), ("data/_truth/truth.json", True),
    ("data/_replaced/old.csv", False), ("models/posterior.nc", False), ("results/visual_check.html", False),
    ("results/last_run.log", False), ("../evil.csv", False), ("standard/../../evil.csv", False),
    ("/etc/passwd.csv", False), ("C:/x.csv", False), ("standard\\x.csv", False), ("standard/.hidden.csv", False),
    ("evil.py", False), ("standard/sub/x.csv", False), ("other/x.csv", False), ("notes.csv", False),
])
def test_only_expected_files_belong_in_a_results_file(name, ok):
    assert rf.allowed(name) is ok


def test_results_file_has_the_dashboard_and_nothing_private_or_heavy(demo_with_results):
    data, name = rf.build(demo_with_results)
    assert name.startswith("TrueMix_demo_test_") and name.endswith(".zip")
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    assert {"manifest.json", "settings.json", "fix_rules.json", "standard/ads_daily.csv",
            "results/model_results.csv", "data/meta_ads_export.csv"} <= names
    assert not any(n.startswith("models/") or n.endswith((".html", ".log")) or "_replaced" in n for n in names)
    manifest = json.loads(z.read("manifest.json"))
    assert manifest["kind"] == rf.KIND and manifest["name"] == "Demo Shop (sample data)"


def test_opening_makes_a_private_copy_that_only_this_tab_sees(demo_with_results):
    data, _ = rf.build(demo_with_results)
    info = rf.open_file(data)
    client = info["client"]
    assert client.startswith(paths.OPENED_PREFIX) and info["same_version"] and info["name"] == "Demo Shop (sample data)"
    assert (paths.CLIENTS_DIR / client / "results" / "model_results.csv").exists()
    assert client not in paths.list_clients()                          # never listed for other visitors
    other = rf.open_file(data)["client"]
    assert other != client                                             # two visitors, two separate copies

    def overview(opened, link=None):
        at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                                 "from src.app.overview import page\npage()", default_timeout=60)
        if opened:
            at.session_state["opened_client"] = opened
            at.session_state["client"] = opened
        if link:
            at.query_params["client"] = link
        return at.run()

    at = overview(client)
    assert not at.exception and at.selectbox(key="client_pick").value == client
    assert at.selectbox(key="client_pick").options == ["Demo Shop (sample data) (opened file)", "Demo Shop (sample data)"]
    assert "Ad spend per month" in {m.label for m in at.metric}        # the dashboard works from the copy
    stranger = overview(None, link=client)                             # someone else with the folder's name in a link
    assert stranger.selectbox(key="client_pick").value != client
    assert not any("opened file" in o for o in stranger.selectbox(key="client_pick").options)

    rf.close(client)
    assert not (paths.CLIENTS_DIR / client).exists()
    gone = overview(client)                                            # a closed copy simply drops out of the picker
    assert not gone.exception and not any("opened file" in o for o in gone.selectbox(key="client_pick").options)


def test_copies_unused_for_hours_are_removed(demo_with_results):
    data, _ = rf.build(demo_with_results)
    old, fresh = rf.open_file(data)["client"], rf.open_file(data)["client"]
    hours_ago = time.time() - (rf.KEEP_HOURS + 1) * 3600
    os.utime(paths.CLIENTS_DIR / old / paths.OPENED_MARKER, (hours_ago, hours_ago))
    rf.sweep()
    assert not (paths.CLIENTS_DIR / old).exists() and (paths.CLIENTS_DIR / fresh).exists()
    assert (paths.CLIENTS_DIR / "demo_test").exists()                  # real clients are never swept


@pytest.mark.parametrize("data, says", [
    (b"not a zip", "not a .zip file"),
    (_zip(GOOD, manifest=False), "no TrueMix label"),
    (_zip(GOOD, manifest={"kind": "something else"}), "isn't a TrueMix results file"),
    (_zip(GOOD, manifest={"kind": rf.KIND, "format": 99}), "newer version"),
    (_zip({**GOOD, "../escape.csv": "x"}), "files a results file never has"),
    (_zip({**GOOD, "run_me.py": "x"}), "files a results file never has"),
    (_zip({"standard/ads_daily.csv": "a"}), "incomplete"),
])
def test_anything_else_is_refused_plainly_and_leaves_nothing_behind(demo_copy, data, says):
    with pytest.raises(UserError, match=says):
        rf.open_file(data)
    assert not list(paths.CLIENTS_DIR.glob(paths.OPENED_PREFIX + "*"))


def test_oversized_files_are_refused(demo_copy, monkeypatch):
    monkeypatch.setattr(rf, "MAX_BYTES", 10)
    with pytest.raises(UserError, match="larger than a results file"):
        rf.open_file(_zip({**GOOD, "results/big.csv": "x" * 100}))


def test_open_page_opens_a_file_for_this_tab(demo_with_results):
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.results_file import page\npage()", default_timeout=60).run()
    assert not at.exception and at.title[0].value == "Open a results file"
    data, _ = rf.build(demo_with_results)
    client = rf.open_file(data)["client"]                              # (AppTest can't drive a file upload)
    at.session_state["opened_client"] = client
    at.run()
    assert "is open in this browser tab" in " ".join(m.value for m in at.markdown)
    at.button(key="close_results").click().run()
    assert not at.exception and not (paths.CLIENTS_DIR / client).exists()


def test_run_page_prepares_the_results_file_and_refuses_to_run_an_opened_copy(demo_with_results, monkeypatch):
    from src.app import style
    monkeypatch.setattr(style, "local_mode", lambda: True)

    def run_page(client, opened=None):
        at = AppTest.from_string("from src.app import style\nstyle.inject_css()\nfrom src.app.run import page\npage()",
                                 default_timeout=120)
        at.session_state["client"] = client
        if opened:
            at.session_state["opened_client"] = opened
        return at.run()

    at = run_page(demo_with_results)
    assert not at.exception
    at.button(key="share_prepare").click().run()
    assert not at.exception
    assert any(e.type == "download_button" for e in at.get("download_button"))
    opened = rf.open_file(rf.build(demo_with_results)[0])["client"]
    at = run_page(opened, opened)
    assert not at.exception and "opened results file" in at.info[0].value


def test_the_chosen_client_survives_a_new_page_reporting_its_default():
    """Found while recording the demo (2026-12-23): after a page change, the new page's client selector briefly
    reported its default (the demo), and the chosen client fell back to it. The choice now lives outside the widget."""
    at = AppTest.from_string(
        "import streamlit as st\nfrom src.app import style\nst.write('CHOSEN', style.client_picker())", default_timeout=30)
    at.session_state["client"] = "real_brand_conjura"
    at.session_state["client_pick"] = "demo_ecommerce"           # what a fresh page's selector reports
    at.run()
    assert not at.exception
    assert at.session_state["client"] == "real_brand_conjura"
    assert at.selectbox(key="client_pick").value == "real_brand_conjura"
    at.selectbox(key="client_pick").set_value("demo_ecommerce").run()   # a person picking another client still works
    assert at.session_state["client"] == "demo_ecommerce"
