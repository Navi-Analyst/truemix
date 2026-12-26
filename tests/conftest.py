"""
Shared test setup. Every test works on a COPY of the demo client in a temporary
folder, so running the tests never changes your real client files.

Run all tests from the project folder:  python -m pytest
"""

import shutil
from importlib.metadata import version

import pytest

import src.core.paths as paths

DEMO = paths.CLIENTS_DIR / "demo_ecommerce"

# Results can differ between library versions (e.g. older pandas hid review bug #3),
# so the tests only run on the versions recorded in requirements.txt.
KEY_LIBRARIES = ("pandas", "numpy")
pinned = dict(line.strip().split("==") for line in (paths.PROJECT_ROOT / "requirements.txt").read_text().splitlines()
              if "==" in line)
mismatch = [f"{lib}: installed {version(lib)}, requirements.txt says {pinned[lib]}"
            for lib in KEY_LIBRARIES if lib in pinned and version(lib) != pinned[lib]]
if mismatch:
    pytest.exit("\nThis Python has different library versions from the project:\n  " + "\n  ".join(mismatch)
                + "\nUsually the project's environment isn't switched on. Run:\n"
                  "    .venv\\Scripts\\Activate.ps1\n    python -m pytest\n", returncode=4)


@pytest.fixture
def demo_copy(tmp_path, monkeypatch):
    """A throwaway copy of demo_ecommerce (data, decisions, clean tables), named 'demo_test'."""
    copy = tmp_path / "clients" / "demo_test"
    shutil.copytree(DEMO / "data", copy / "data")
    shutil.copytree(DEMO / "standard", copy / "standard")
    shutil.copy(DEMO / "fix_rules.json", copy / "fix_rules.json")
    (copy / "results").mkdir()
    monkeypatch.setattr(paths, "CLIENTS_DIR", tmp_path / "clients")   # point every module at the copy
    _confirm_lift_test_types("demo_test")
    return "demo_test"


def _confirm_lift_test_types(client):
    """Make the copy's decisions predictable: the owner has confirmed each suggested lift-test type
    (in the demo, LT-002 = holdout), whatever they answered in their real folder so far."""
    from src.data_ops.checks import run_checks
    from src.data_ops.fixes import load_rules, save_decision, suggest_fix
    from src.data_ops.load_data import load_client

    paths_ = paths.client_paths(client)
    rules = [r for r in load_rules(client) if r.get("action") != "set_test_type"
             and not str(r.get("id", "")).startswith("Lift tests|")]
    paths_["rules"].write_text(__import__("json").dumps(rules, indent=2))
    tables, report = load_client(client)
    for _, i in run_checks(tables, report)[1].iterrows():
        if i["code"] == "lift_test_type_missing":
            save_decision(client, rules, suggest_fix(i, tables["ads_daily"], None, tables["lift_tests"]), "approved")

    # Re-publish the copy's clean tables with today's code (as the owner's pipeline run does).
    import contextlib
    import io
    from src.data_ops.pipeline import publish
    with contextlib.redirect_stdout(io.StringIO()):
        published, waiting = publish(client)
    assert published, f"demo copy could not publish: {waiting}"
