"""Checks on both sources before anything is modelled or published."""
from __future__ import annotations

import pandas as pd

CORE = {"USD", "JPY", "GBP", "CHF", "CNY", "INR"}


class ContractError(ValueError):
    pass


def check_ecb(df: pd.DataFrame, min_rows: int = 50) -> None:
    errors = []
    if len(df) < min_rows:
        errors.append(f"only {len(df)} rows")
    missing = CORE - set(df["currency"])
    if missing:
        errors.append(f"core currencies missing: {sorted(missing)}")
    if (df["rate_per_eur"] <= 0).any():
        errors.append("non-positive rates")
    if df.duplicated(["date", "currency"]).any():
        errors.append("duplicate (date, currency) rows")
    if (df["date"].dt.day_of_week >= 5).any():
        errors.append("weekend dates in a business-day series")
    # a >25% move in one business day is a data error for these currencies, not a market event
    d = df.sort_values("date").groupby("currency")["rate_per_eur"].pct_change().abs()
    jumps = df.loc[d > 0.25, ["date", "currency"]]
    jumps = jumps[jumps["currency"].isin(CORE)]
    if len(jumps):
        errors.append(f"implausible daily jumps: {jumps.head(3).to_dict('records')}")
    if errors:
        raise ContractError("ECB: " + "; ".join(errors))


def check_er_api(payload: dict) -> None:
    errors = []
    if payload.get("result") != "success":
        errors.append(f"result={payload.get('result')}")
    if payload.get("base_code") != "USD":
        errors.append(f"base_code={payload.get('base_code')}")
    rates = payload.get("rates") or {}
    if rates.get("USD") != 1:
        errors.append("USD rate is not 1")
    if not rates.get("BDT") or not 50 < rates["BDT"] < 500:
        errors.append(f"implausible BDT rate {rates.get('BDT')}")
    if any(not isinstance(v, (int, float)) or v <= 0 for v in rates.values()):
        errors.append("non-positive or non-numeric rates")
    if not isinstance(payload.get("time_last_update_unix"), int):
        errors.append("missing time_last_update_unix")
    if errors:
        raise ContractError("ER-API: " + "; ".join(errors))
