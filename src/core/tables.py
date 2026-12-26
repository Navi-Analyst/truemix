"""
tables.py: how modules hand data to each other.

  save_table(df, client, "ads_daily")   checks the contract, then saves the file
  load_table(client, "ads_daily")       reads it back, with dates as real dates

save_table refuses a table that is missing a required column, so the contracts
in schema.py are enforced automatically rather than by memory.
"""

import hashlib

import pandas as pd

from src.core.paths import client_paths
from src.core.profiles import client_settings, modelling_grain, modelling_window, profile_path
from src.core.schema import CONTRACTS


def _path(client, name):
    folder, _ = CONTRACTS[name]
    return client_paths(client)[folder] / f"{name}.csv"


def _check_contract(df, name):
    """Stop if df is not a known table or is missing one of its required columns."""
    if name not in CONTRACTS:
        raise ValueError(f"'{name}' is not a standard table. Known tables: {', '.join(CONTRACTS)}")
    required = CONTRACTS[name][1]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Can't save '{name}': missing required column(s) {missing}")
    return required


def save_table(df, client, name):
    """Check that df meets the contract, then save it. Returns the file path."""
    required = _check_contract(df, name)
    extras = [c for c in df.columns if c not in required]
    path = _path(client, name)
    path.parent.mkdir(exist_ok=True)
    df[required + extras].to_csv(path, index=False)
    return path


def save_rows(df, client, name, keys=("model", "target")):
    """Replace only the rows for these keys (e.g. one model on one target) and keep the rest.
    Lets each model write into shared tables like model_results without wiping the others,
    and keeps revenue and transactions results side by side."""
    # Check the NEW rows first: once merged with the saved file, a missing column would be hidden.
    _check_contract(df, name)
    keys = list(keys)
    missing_keys = [k for k in keys if k not in df.columns]
    if missing_keys:
        raise ValueError(f"Can't save rows to '{name}': missing key column(s) {missing_keys}")
    path = _path(client, name)
    if path.exists():
        existing = load_table(client, name)
        if all(k in existing.columns for k in keys):
            new_keys = set(map(tuple, df[keys].astype(str).to_numpy()))
            keep = [tuple(r) not in new_keys for r in existing[keys].astype(str).to_numpy()]
            df = pd.concat([existing[keep], df], ignore_index=True)
    return save_table(df, client, name)


def remove_table(client, name):
    """Delete a saved table (e.g. an optional input the client no longer provides).
    Returns True if there was one to delete."""
    path = _path(client, name)
    if path.exists():
        path.unlink()
        return True
    return False


def _content(path):
    """A file's bytes with line endings made the same everywhere. Windows ends lines with two
    characters and Linux with one, so without this the same data would get a different
    fingerprint on the hosted app or GitHub than on your PC."""
    return path.read_bytes().replace(b"\r\n", b"\n")


def data_version(client, names=("ads_daily", "site_daily", "marketing_events", "lift_tests", "incomplete_days")):
    """A short fingerprint (e.g. 'a3f9c210') of everything the models' answers depend on:
    the input tables, the chosen modelling window and the business profile (holiday calendar,
    targets). Results stamped with it can later be recognised as made from older inputs."""
    digest = hashlib.sha256(f"window={modelling_window(client)}".encode())
    if modelling_grain(client) != "daily":                 # added only when set, so daily fingerprints are unchanged
        digest.update(f"grain={modelling_grain(client)}".encode())
    if client_settings(client).get("use_incomplete_days"):  # also only when set (data reliability phase 4)
        digest.update(b"use_incomplete_days")
    digest.update(b"profile=" + _content(profile_path(client)))
    for name in names:
        path = _path(client, name)
        if path.exists():
            digest.update(name.encode() + _content(path))
    return digest.hexdigest()[:8]


def load_table(client, name):
    """Read a standard table saved by another module."""
    path = _path(client, name)
    if not path.exists():
        raise FileNotFoundError(f"No '{name}' table for client '{client}' yet ({path}). "
                                f"Run the module that produces it first.")
    # data_version is a code like "a3f9c210"; one made only of digits (about 1 in 40) must stay text,
    # or it stops matching and good results look like they came from older data (found 2026-12-15)
    df = pd.read_csv(path, dtype={"data_version": str})
    for col in df.columns:                    # "date", "start_date", "end_date"... become real dates
        if col == "date" or col.endswith("_date"):
            df[col] = pd.to_datetime(df[col])
    return df
