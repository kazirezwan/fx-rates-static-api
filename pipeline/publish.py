"""Publish the static, versioned JSON/CSV API and the docs site."""
from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from pipeline.model import cross

SITE_SRC = Path(__file__).resolve().parents[1] / "site"
BASES = ["EUR", "USD", "BDT", "GBP", "INR", "JPY"]


def _round(v: float) -> float:
    return float(f"{v:.6g}")


def publish(m: dict, out: Path, run_stats: dict) -> dict:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE_SRC, out)
    api = out / "api" / "v1"
    for sub in ("latest", "history", "daily"):
        (api / sub).mkdir(parents=True, exist_ok=True)
    fact, dim = m["fact"], m["dim"]
    obs = fact[~fact["is_filled"]]
    latest_rows = obs.sort_values("date").groupby("currency").tail(1)
    latest_rows = latest_rows[latest_rows["currency"].isin(dim.loc[dim["active"], "currency"])]
    latest = {r.currency: {"rate": _round(r.rate_per_eur), "date": r.date.date().isoformat(), "source": r.source}
              for r in latest_rows.itertuples()}
    generated = datetime.now(UTC).isoformat(timespec="seconds")
    write = lambda path, obj: path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))  # noqa: E731
    write(api / "latest.json", {"base": "EUR", "generated_at": generated, "rates": latest})
    per_eur = {c: v["rate"] for c, v in latest.items()}
    for base in BASES:
        if base == "EUR" or base in per_eur:
            write(api / "latest" / f"{base}.json", {"base": base, "generated_at": generated,
                                                    "rates": {c: _round(v) for c, v in sorted(cross(per_eur, base).items())}})
    for cur, g in obs.groupby("currency"):
        write(api / "history" / f"{cur}.json", {"currency": cur, "unit": "per 1 EUR", "source": g["source"].iloc[0],
                                                "data": [[d.date().isoformat(), _round(v)] for d, v in zip(g["date"], g["rate_per_eur"], strict=True)]})
    ecb_days = sorted(obs.loc[obs["source"] == "ECB", "date"].unique())[-30:]
    for d in ecb_days:
        day = fact[fact["date"] == d]
        write(api / "daily" / f"{pd.Timestamp(d).date().isoformat()}.json",
              {"base": "EUR", "date": pd.Timestamp(d).date().isoformat(),
               "rates": {r.currency: {"rate": _round(r.rate_per_eur), "filled": bool(r.is_filled)} for r in day.itertuples()}})
    currencies = json.loads(dim.to_json(orient="records", date_format="iso"))
    write(api / "currencies.json", currencies)
    write(api / "reconciliation.json", json.loads(m["reconciliation"].head(500).to_json(orient="records", date_format="iso")))
    downloads = out / "downloads"
    downloads.mkdir()
    fact.to_parquet(downloads / "fact_rate.parquet", index=False, compression="zstd")
    recent = fact[fact["date"] >= fact["date"].max() - pd.Timedelta(days=365)]
    recent.pivot_table(index="date", columns="currency", values="rate_per_eur").round(6).to_csv(downloads / "rates_last_365_days_filled.csv")
    meta = {
        "dataset": "fx_rates_static_api",
        "generated_at": generated,
        "source": "ECB euro foreign exchange reference rates; ExchangeRate-API open endpoint for currencies the ECB does not publish",
        "grain": "one row per calendar day and currency (rate per 1 EUR; weekends/holidays filled and flagged)",
        "overall": m["stats"],
        "row_counts": {"fact_rate": len(fact), "currencies": len(dim), "latest": len(latest), "reconciliation": len(m["reconciliation"])},
        "schema": [{"name": c, "type": str(t)} for c, t in fact.dtypes.items()],
        "last_run": run_stats,
    }
    (out / "data").mkdir(exist_ok=True)
    (out / "data" / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
    write(api / "meta.json", meta)
    return {"latest_currencies": len(latest), "history_files": obs["currency"].nunique(), "daily_files": len(ecb_days)}
