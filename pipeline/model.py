"""Star-schema-ish model in DuckDB: dim_currency, fact_rate (calendar-complete, gap-filled and flagged),
plus derived rates for currencies the ECB does not publish, and a cross-source reconciliation."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

# currencies taken from the secondary source (not published by the ECB)
EXTRA = ["BDT", "PKR", "NPR", "LKR", "AED", "SAR", "NGN", "KES", "EGP", "VND"]
NAMES = {
    "USD": "US dollar", "JPY": "Japanese yen", "BGN": "Bulgarian lev", "CZK": "Czech koruna", "DKK": "Danish krone",
    "GBP": "Pound sterling", "HUF": "Hungarian forint", "PLN": "Polish zloty", "RON": "Romanian leu", "SEK": "Swedish krona",
    "CHF": "Swiss franc", "ISK": "Icelandic krona", "NOK": "Norwegian krone", "TRY": "Turkish lira", "AUD": "Australian dollar",
    "BRL": "Brazilian real", "CAD": "Canadian dollar", "CNY": "Chinese yuan renminbi", "HKD": "Hong Kong dollar",
    "IDR": "Indonesian rupiah", "ILS": "Israeli shekel", "INR": "Indian rupee", "KRW": "South Korean won", "MXN": "Mexican peso",
    "MYR": "Malaysian ringgit", "NZD": "New Zealand dollar", "PHP": "Philippine peso", "SGD": "Singapore dollar",
    "THB": "Thai baht", "ZAR": "South African rand", "BDT": "Bangladeshi taka", "PKR": "Pakistani rupee",
    "NPR": "Nepalese rupee", "LKR": "Sri Lankan rupee", "AED": "UAE dirham", "SAR": "Saudi riyal", "NGN": "Nigerian naira",
    "KES": "Kenyan shilling", "EGP": "Egyptian pound", "VND": "Vietnamese dong",
}


def load_snapshots(store: Path) -> pd.DataFrame:
    rows = []
    for p in sorted((store / "er_api").glob("date=*/snapshot.json")):
        snap = json.loads(p.read_text())
        day = p.parent.name.split("=", 1)[1]
        for cur, v in snap["rates"].items():
            rows.append({"date": pd.Timestamp(day), "currency": cur, "per_usd": float(v)})
    return pd.DataFrame(rows, columns=["date", "currency", "per_usd"])


def build(ecb: pd.DataFrame, snapshots: pd.DataFrame) -> dict:
    con = duckdb.connect()
    con.register("ecb_df", ecb)
    con.register("snap_df", snapshots)
    con.execute("create table ecb as select cast(date as date) as date, currency, rate_per_eur from ecb_df")
    con.execute("create table snap as select cast(date as date) as date, currency, per_usd from snap_df")
    con.execute("""
        create table ranges as select currency, min(date) as first_date, max(date) as last_date from ecb group by 1""")
    con.execute("""
        create table calendar as
        select cast(d as date) as date, dayofweek(d) not in (0, 6) as is_weekday
        from range((select min(date) from ecb), (select max(date) from ecb) + interval 1 day, interval 1 day) t(d)""")
    # calendar-complete fact: every day inside each currency's active range, last observation carried forward
    con.execute("""
        create table fact_ecb as
        select c.date, r.currency,
               last_value(e.rate_per_eur ignore nulls) over (partition by r.currency order by c.date) as rate_per_eur,
               e.rate_per_eur is null as is_filled,
               'ECB' as source
        from calendar c join ranges r on c.date between r.first_date and r.last_date
        left join ecb e on e.date = c.date and e.currency = r.currency""")
    # derived: X per EUR = X per USD (secondary source) * USD per EUR (ECB, same day, filled)
    extras = ", ".join(f"'{c}'" for c in EXTRA)
    # EUR/USD from the latest ECB fixing on or before the snapshot day (ASOF join): the secondary source
    # updates at 00:00 UTC, the ECB at about 16:00 CET, so same-day matches are not guaranteed
    con.execute("create table usd as select date, rate_per_eur from fact_ecb where currency = 'USD' order by date")
    con.execute(f"""
        create table fact_extra as
        select s.date, s.currency, s.per_usd * u.rate_per_eur as rate_per_eur, false as is_filled,
               'ExchangeRate-API (per USD) x ECB EUR/USD' as source
        from snap s asof join usd u on s.date >= u.date
        where s.currency in ({extras})""")
    con.execute("create table fact_rate as select * from fact_ecb union all select * from fact_extra")
    reconciliation = con.execute("""
        select s.date, s.currency, round(e.rate_per_eur, 6) as ecb, round(s.per_usd * u.rate_per_eur, 6) as secondary,
               round(100 * abs(s.per_usd * u.rate_per_eur / e.rate_per_eur - 1), 3) as abs_diff_pct
        from snap s
        asof join (select * from fact_ecb where not is_filled) e on e.currency = s.currency and s.date >= e.date
        asof join usd u on s.date >= u.date
        where s.currency <> 'USD'
        order by s.date desc, abs_diff_pct desc""").df()
    dim = con.execute("""
        select currency, min(date) as first_date, max(date) as last_date, any_value(source) as source,
               max(date) = (select max(date) from fact_rate where source = any_value(f.source)) as active
        from fact_rate f where not is_filled group by currency order by currency""").df()
    dim["name"] = dim["currency"].map(NAMES).fillna("")
    fact = con.execute("select * from fact_rate order by currency, date").df()
    stats = con.execute("""select (select max(date) from ecb), (select count(*) from ecb), (select count(distinct currency) from ecb),
                                  (select count(*) from fact_rate), (select count(*) from fact_rate where is_filled),
                                  (select count(distinct date) from snap)""").fetchall()[0]
    return {"fact": fact, "dim": dim, "reconciliation": reconciliation,
            "stats": {"ecb_last_date": str(stats[0]), "ecb_observations": stats[1], "ecb_currencies": stats[2],
                      "fact_rows": stats[3], "filled_rows": stats[4], "secondary_snapshot_days": stats[5]}}


def cross(rates_per_eur: dict[str, float], base: str) -> dict[str, float]:
    """Rates expressed per 1 unit of `base`, triangulated through EUR."""
    table = {"EUR": 1.0, **rates_per_eur}
    b = table[base]
    return {c: v / b for c, v in table.items() if c != base}
