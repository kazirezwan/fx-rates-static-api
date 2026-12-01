"""Sources: ECB euro foreign exchange reference rates (authoritative, full history) and the open
ExchangeRate-API endpoint (daily snapshot, used only for currencies the ECB does not publish, e.g. BDT)."""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ECB_ZIP = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
ER_API = "https://open.er-api.com/v6/latest/USD"
USER_AGENT = "fx-rates-static-api/1.0 (+https://github.com/kazirezwan/fx-rates-static-api)"


def _get(url: str, attempts: int = 5, base_delay: float = 2.0, session=None) -> requests.Response:
    session = session or requests.Session()
    last = None
    for i in range(attempts):
        try:
            r = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            last = e
            if i < attempts - 1:
                time.sleep(base_delay * 2**i)
    raise RuntimeError(f"giving up on {url}: {last}")


def parse_ecb_csv(text: str) -> pd.DataFrame:
    """Wide ECB CSV (Date, USD, JPY, ...; 'N/A' for missing; trailing comma) -> long (date, currency, rate_per_eur)."""
    wide = pd.read_csv(io.StringIO(text), na_values=["N/A"], keep_default_na=False)
    wide = wide.loc[:, ~wide.columns.str.startswith("Unnamed")]
    wide.columns = [c.strip() for c in wide.columns]
    long = wide.melt(id_vars="Date", var_name="currency", value_name="rate_per_eur").dropna()
    long["date"] = pd.to_datetime(long.pop("Date"))
    return long[["date", "currency", "rate_per_eur"]].sort_values(["currency", "date"]).reset_index(drop=True)


def fetch_ecb() -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(_get(ECB_ZIP).content)) as z:
        return parse_ecb_csv(z.read("eurofxref-hist.csv").decode("utf-8"))


def fetch_er_api() -> dict:
    return _get(ER_API).json()


def load_ecb_fixture(path: Path) -> pd.DataFrame:
    return parse_ecb_csv(path.read_text())


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())
