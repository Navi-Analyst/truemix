"""
paths.py: where each client's files live. Shared by every module.

  clients/<client>/data/           raw exports (input to Data Ops)
  clients/<client>/fix_rules.json  approved / rejected fixes
  clients/<client>/change_log.csv  audit trail
  clients/<client>/standard/       Data Ops output (clean standard tables)
  clients/<client>/results/        Measurement and Optimization output
"""

import sys
from pathlib import Path

from src.core.errors import UserError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CLIENTS_DIR = PROJECT_ROOT / "clients"
DEFAULT_CLIENT = "demo_ecommerce"


OPENED_PREFIX = "_opened_"      # a results file opened in the app (src/app/results_file.py): one visit's own copy
OPENED_MARKER = ".last_used"    # touched on every page view; copies unused for a while are removed


def list_clients():
    """Names of all client folders. Folders starting with "_" are private copies (an opened results file):
    only the visit that opened one sees it."""
    if not CLIENTS_DIR.exists():
        return []
    return sorted(p.name for p in CLIENTS_DIR.iterdir() if p.is_dir() and not p.name.startswith("_"))


def is_opened(client):
    """True for a results file opened in the app (a temporary, private copy)."""
    return str(client).startswith(OPENED_PREFIX)


def client_paths(client):
    """Where one client's files live. Stops with a helpful message if the client doesn't exist."""
    root = CLIENTS_DIR / client
    if not root.is_dir():
        raise UserError(f"No client called '{client}'. Existing clients: {', '.join(list_clients()) or 'none'}\n"
                 f"To add one, create the folder clients\\{client}\\data and put their CSV exports in it.")
    return {"root": root, "data": root / "data", "rules": root / "fix_rules.json",
            "log": root / "change_log.csv", "standard": root / "standard", "results": root / "results"}


def show_path(path):
    """A path for messages: short (relative to the project) when possible, full otherwise."""
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def client_from_command_line():
    """The client name typed after the command, e.g. python -m src.data_ops.pipeline acme_shoes"""
    names = [a for a in sys.argv[1:] if not a.startswith("--")]      # options like --full are not client names
    return names[0] if names else DEFAULT_CLIENT
