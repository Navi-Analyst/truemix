"""
profiles.py: business-profile settings (target choices, holiday calendar, ...).

Profiles live in config/profiles/<name>.json. A client can pick its profile and
default target in clients/<client>/settings.json, and optionally limit the modelling
window to part of their history, for example:
  {"profile": "ecommerce", "target": "transactions",
   "start_date": "2025-01-01", "end_date": "2026-11-24"}
"grain": "weekly" makes EVERY model work on weekly totals (for clients whose exports are weekly).
Without that file, a client uses the e-commerce profile, its default target and all their data.
"""

import json

import pandas as pd

from src.core.errors import UserError
from src.core.paths import PROJECT_ROOT, client_paths

PROFILES_DIR = PROJECT_ROOT / "config" / "profiles"


def client_settings(client):
    path = client_paths(client)["root"] / "settings.json"
    return json.loads(path.read_text()) if path.exists() else {}


def profile_path(client):
    """The file of the business profile this client uses."""
    return PROFILES_DIR / f"{client_settings(client).get('profile', 'ecommerce')}.json"


def load_profile(client):
    """The business profile this client uses."""
    return json.loads(profile_path(client).read_text())


def all_targets():
    """Every target name any business profile knows (e.g. revenue, transactions)."""
    return sorted({t for p in PROFILES_DIR.glob("*.json") for t in json.loads(p.read_text())["targets"]})


def choose_target(client, requested=None):
    """The target to model: what you asked for, else the client's setting, else the profile default."""
    profile = load_profile(client)
    target = requested or client_settings(client).get("target") or profile["default_target"]
    if target not in profile["targets"]:
        raise UserError(f"'{target}' isn't a target for the {profile['profile']} profile. "
                         f"Choose one of: {', '.join(profile['targets'])}")
    return target, profile["targets"][target]


GUARDRAILS_DIR = PROJECT_ROOT / "config" / "guardrails"


def profit_margin(client):
    """The client's profit margin as a share (0.4 = 40%), or None if not set yet.
    Meant as the margin left after product cost, shipping, payment fees and returns, before ad spend."""
    value = client_settings(client).get("profit_margin")
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise UserError(f"'profit_margin' in settings.json should be a share like 0.4 (for 40%), not '{value}'.")
    if not 0 < value <= 1:
        raise UserError(f"'profit_margin' in settings.json should be between 0 and 1 (0.4 = 40%), not {value}.")
    return value


def break_even(client, target=None):
    """How much revenue each $1 of ads must bring back to pay for itself: $1 / profit margin
    (40% margin -> $2.50). Without a margin it stays $1 (revenue only), and says so.
    Returns {"value", "margin", "text"}; value is None for targets that aren't money (e.g. orders)."""
    target, info = choose_target(client, target)
    if not info.get("is_money"):
        return {"value": None, "margin": None, "text": ""}
    margin = profit_margin(client)
    if margin is None:
        return {"value": 1.0, "margin": None,
                "text": "$1.00 back per $1 (no profit margin set yet, so this ignores product costs)"}
    return {"value": 1 / margin, "margin": margin,
            "text": f"${1 / margin:.2f} back per $1 (your {margin:.0%} profit margin)"}


def guardrails(client):
    """The budget planner's limits: the profile's defaults (config/guardrails/<profile>.json),
    with any the client set in settings.json -> "guardrails" on top."""
    name = client_settings(client).get("profile", "ecommerce")
    path = GUARDRAILS_DIR / f"{name}.json"
    limits = json.loads(path.read_text()) if path.exists() else {}
    limits.pop("why", None)
    own = client_settings(client).get("guardrails", {})
    unknown = set(own) - set(limits)
    if unknown:
        raise UserError(f"settings.json -> guardrails: unknown setting(s) {sorted(unknown)}. "
                        f"Known: {sorted(limits)}.")
    limits.update(own)
    for key in ("max_change", "max_share"):
        if not 0 < float(limits[key]) <= 1:
            raise UserError(f"Guardrail '{key}' should be a share between 0 and 1 (e.g. 0.3 for 30%), "
                            f"not {limits[key]}.")
    return limits


def modelling_window(client):
    """The (start, end) dates chosen in settings.json; either can be None, meaning "use all data"."""
    settings = client_settings(client)
    window = []
    for key in ("start_date", "end_date"):
        value = settings.get(key)
        try:
            window.append(pd.Timestamp(value) if value else None)
        except ValueError:
            raise UserError(f"'{key}' in settings.json should look like 2025-01-31, not '{value}'.")
    return tuple(window)


def model3_run(client):
    """Model 3's full-run length: "long" (4 chains x 2,000 draws; the default since 2026-12-15, after it passed
    36 of 39 real brands) or "standard" (4 chains x 1,000 draws; the demo keeps it, because its targets were
    frozen on that run). Set with "model3_run" in settings.json."""
    run = client_settings(client).get("model3_run", "long")
    if run not in ("long", "standard"):
        raise UserError(f"'model3_run' in settings.json should be long or standard, not '{run}'.")
    return run


def modelling_grain(client):
    """"daily" (the default), or "weekly" when settings.json says the client's data are weekly."""
    grain = client_settings(client).get("grain", "daily")
    if grain not in ("daily", "weekly"):
        raise UserError(f"'grain' in settings.json should be daily or weekly, not '{grain}'.")
    return grain


def channel_type(campaign, platform, profile):
    """A campaign's channel type (e.g. paid_search, retargeting, paid_video): the first keyword rule
    that matches its name, else its platform's default, else "other". Rules live in the profile."""
    rules = profile.get("channel_types", {})
    name = str(campaign).lower()
    for keyword, kind in rules.get("keyword_rules", []):
        if keyword in name:
            return kind
    return rules.get("platform_defaults", {}).get(platform, "other")


def shape_group(campaign, platform, profile):
    """Which curve-shape preference a campaign gets: "concave", "s_allowed" or "neutral"."""
    kind = channel_type(campaign, platform, profile)
    return profile.get("channel_types", {}).get("shape_group", {}).get(kind, "neutral")


def holiday_flags(dates, profile):
    """One 0/1 column per holiday period in the profile."""
    dates = pd.DatetimeIndex(dates)
    flags = pd.DataFrame(index=dates)
    for h in profile["holidays"]:
        flags[h["name"]] = ((dates.month == h["month"]) & (dates.day >= h["first_day"])
                            & (dates.day <= h["last_day"])).astype(float)
    return flags


def is_holiday(date, profile):
    """True if one date falls in any of the profile's holiday periods."""
    return bool(holiday_flags([date], profile).to_numpy().any())
