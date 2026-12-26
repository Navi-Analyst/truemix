"""
units.py: money in one currency and in whole units, before anything is checked or modelled.

Two things go wrong when exports from several platforms and countries are added together:
1. **Units.** Some exports count money in "micros" (Google Ads' API: 1 dollar = 1,000,000). A mapping says which
   SOURCE column to divide and by how much ("divide": {"metrics.cost_micros": 1000000}); only that column changes,
   never impressions or clicks. A column whose name says "micros" without such a rule is reported.
2. **Currency.** An export may say which currency each row is in (a "currency" column in its mapping). Amounts
   (spend, conversion value, revenue) are converted into the client's reporting currency (settings.json ->
   "currency", default USD) at that DAY's rate from an exchange-rate file the client provides
   (kind "fx": date, from, to, rate; 1 unit of `from` = `rate` units of `to`). The reverse pair (USD -> EUR when
   EUR -> USD is needed) is used as 1 / rate; that is exact, not a guess. A rate that is missing is NEVER guessed
   (not from the day before, not from an average): the rows stay unconverted and the Currency check fails, which
   blocks publishing until the rates are added. Rows with no currency are taken to be in the reporting currency.

Data reliability, phase 2 (2026-12-21). Part of Data Ops; used by load_data.py.
"""

import re

import numpy as np
import pandas as pd

AMOUNTS = {"ads_daily": ["spend", "conv_value"], "site_daily": ["revenue"]}
CODE = re.compile(r"^[A-Z]{3}$")
DEFAULT_CURRENCY = "USD"


def divide(df, mapping, found):
    """Apply the mapping's unit rules to the standard columns. Returns (df, notes, warnings)."""
    notes, warnings = [], []
    rules = mapping.get("divide", {})
    for src, by in rules.items():
        if src in found:
            std = mapping["columns"][src]
            df[std] = df[std] / float(by)
            notes.append(f"{src} ÷ {float(by):,.0f}")
    for src in found:
        if "micro" in str(src).lower() and src in mapping["columns"] and src not in rules:
            warnings.append(f"{src} looks like it's in micros (millionths) but the mapping doesn't divide it")
    return df, notes, warnings


def clean_codes(series):
    """Currency codes as upper-case text; blanks stay blank."""
    return series.astype("string").str.strip().str.upper().replace("", pd.NA)


def rate_table(fx, reporting):
    """{(date, currency): rate into the reporting currency} from the exchange-rate rows (direct, or 1 / reverse)."""
    if fx is None or fx.empty:
        return {}
    fx = fx.dropna(subset=["date", "from_currency", "to_currency", "rate"]).copy()
    fx["from_currency"], fx["to_currency"] = clean_codes(fx["from_currency"]), clean_codes(fx["to_currency"])
    fx = fx[pd.to_numeric(fx["rate"], errors="coerce") > 0]
    rates = {}
    for _, r in fx[fx["to_currency"] == reporting].iterrows():
        rates[(r["date"], r["from_currency"])] = float(r["rate"])
    for _, r in fx[fx["from_currency"] == reporting].iterrows():
        rates.setdefault((r["date"], r["to_currency"]), 1 / float(r["rate"]))
    return rates


def convert(df, table, rates, reporting):
    """Convert one table's amounts into the reporting currency. Rows that can't be converted keep their numbers
    and are listed. Returns (df without the currency column, problems): problems = one dict per currency that
    couldn't be converted: {currency, days, first, last, rows, why}."""
    if "currency" not in df.columns:
        return df, []
    df = df.copy()
    code = clean_codes(df["currency"])
    foreign = code.notna() & (code != reporting)
    problems = []
    if foreign.any():
        rate = pd.Series(np.nan, index=df.index)
        for (day, cur), idx in df[foreign].groupby([df["date"], code]).groups.items():
            if (day, cur) in rates:
                rate[idx] = rates[(day, cur)]
        for col in AMOUNTS.get(table, []):
            if col in df.columns:
                df.loc[foreign & rate.notna(), col] = (df.loc[foreign & rate.notna(), col].astype(float)
                                                       * rate[foreign & rate.notna()])
        missing = df[foreign & rate.isna()]
        for cur, g in missing.groupby(code[missing.index]):
            why = ("isn't a 3-letter currency code (e.g. EUR, GBP)" if not CODE.match(str(cur))
                   else f"has no {cur} → {reporting} exchange rate")
            days = g["date"].dropna()
            problems.append({"currency": cur, "rows": len(g), "days": days.nunique(), "why": why,
                             "first": days.min() if len(days) else None, "last": days.max() if len(days) else None})
    return df.drop(columns=["currency"]), problems


def describe(problem, reporting):
    """One plain sentence for the Currency check."""
    p = problem
    if p["why"].startswith("isn't"):
        return f"'{p['currency']}' {p['why']}: {p['rows']:,} row(s) can't be converted to {reporting}"
    span = (f" ({pd.Timestamp(p['first']):%Y-%m-%d} to {pd.Timestamp(p['last']):%Y-%m-%d})"
            if p["first"] is not None else "")
    return (f"no {p['currency']} → {reporting} exchange rate for {p['days']:,} day(s){span}, {p['rows']:,} row(s): "
            f"add those days to the exchange-rate file (TrueMix never guesses a rate)")
