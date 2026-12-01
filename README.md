# FX rates static API

[![Pipeline + Pages](https://github.com/kazirezwan/fx-rates-static-api/actions/workflows/pipeline.yml/badge.svg)](https://github.com/kazirezwan/fx-rates-static-api/actions/workflows/pipeline.yml)

**Live API + docs:** https://kazirezwan.github.io/fx-rates-static-api/ · rebuilt daily after the ECB fixing

A free exchange-rate API that is just files: a daily pipeline rebuilds a versioned set of JSON and CSV
endpoints from the **ECB euro reference rates** (full history since 1999) and serves them from GitHub
Pages' CDN. Currencies the ECB does not publish (Bangladeshi taka and nine others) come from a
secondary source and are converted to per-EUR through the ECB EUR/USD rate, with a reconciliation
report that compares the two sources wherever they overlap.

```bash
curl https://kazirezwan.github.io/fx-rates-static-api/api/v1/latest/USD.json   # cross rates per 1 USD
curl https://kazirezwan.github.io/fx-rates-static-api/api/v1/history/BDT.json  # every captured BDT value
```

| Endpoint | Content |
|---|---|
| `api/v1/latest.json` | latest rate per EUR for every active currency, with its date and source |
| `api/v1/latest/{EUR,USD,BDT,GBP,INR,JPY}.json` | cross rates, triangulated through EUR |
| `api/v1/history/{CUR}.json` | observed values only (no filled weekends) |
| `api/v1/daily/{date}.json` | last 30 ECB business days, all currencies, `filled` flag |
| `api/v1/currencies.json` | currency dimension (name, first/last date, source, active) |
| `api/v1/reconciliation.json` | secondary vs ECB for overlapping currencies |
| `downloads/fact_rate.parquet`, `downloads/rates_last_365_days_filled.csv` | bulk downloads |

## Data engineering inside

- **Full refresh + accumulating snapshots.** ECB history is re-downloaded and rebuilt every day (idempotent
  by construction). The secondary source only offers "latest", so each daily snapshot is stored raw on the
  `data` branch and history accumulates from the first run.
- **Contracts on both sources.** ECB: row count, core currencies present, positive rates, no duplicates, no
  weekend dates, no >25% one-day jumps in core currencies. Secondary: `result = success`, USD base, USD = 1,
  plausible BDT, numeric rates.
- **Calendar-complete fact table.** Every calendar day inside each currency's active range, last observation
  carried forward and **flagged** `is_filled`. Discontinued currencies (e.g. CYP) are never filled forward to today.
- **Time alignment.** The secondary source updates at 00:00 UTC and the ECB at about 16:00 CET, so derived rates
  and reconciliation use DuckDB **ASOF joins** (latest ECB fixing on or before the snapshot), not same-day equality.
- **Cross rates** are computed through EUR (`rate(base→quote) = quote_per_eur / base_per_eur`); tests check
  round-trip consistency.
- `data/meta.json` publishes freshness, schema and run stats for [data-quality-observatory](https://github.com/kazirezwan/data-quality-observatory).

## Tests

`pytest` (8 tests): ECB CSV quirks (`N/A`, trailing comma), both contracts (weekend dates, jumps, missing core
currencies, multiple secondary violations), fill flags on weekends and holidays without extending discontinued
currencies, BDT derivation through the ASOF-matched EUR/USD, cross-rate consistency, idempotent snapshot
storage, and an end-to-end API build.

```bash
pip install -r requirements.txt && pytest -q
python -m pipeline.run --store /tmp/s --site /tmp/site --ecb-fixture tests/fixtures/eurofxref-hist.csv --er-fixture tests/fixtures/er_api.json
```

ECB reference rates are for information only. Secondary rates: [Rates By Exchange Rate API](https://www.exchangerate-api.com).
Not for trading. MIT licence.
