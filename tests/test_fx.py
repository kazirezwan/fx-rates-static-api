import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from pipeline.contract import ContractError, check_ecb, check_er_api
from pipeline.model import build, cross, load_snapshots
from pipeline.run import run, save_snapshot
from pipeline.sources import load_ecb_fixture

FIX = Path(__file__).parent / "fixtures"
ECB = FIX / "eurofxref-hist.csv"
ER = json.loads((FIX / "er_api.json").read_text())


@pytest.fixture(scope="module")
def ecb():
    return load_ecb_fixture(ECB)


def test_parse_handles_na_and_trailing_comma(ecb):
    assert "Unnamed: 32" not in ecb.columns and set(ecb.columns) == {"date", "currency", "rate_per_eur"}
    assert ecb[ecb.currency == "CYP"].shape[0] == 3  # N/A rows dropped, only real observations kept
    assert ecb[ecb.currency == "USD"].shape[0] == 15


def test_ecb_contract(ecb):
    check_ecb(ecb)
    weekend = pd.concat([ecb, pd.DataFrame([{"date": pd.Timestamp("2026-11-29"), "currency": "USD", "rate_per_eur": 1.05}])])
    with pytest.raises(ContractError, match="weekend"):
        check_ecb(weekend)
    jump = ecb.copy()
    jump.loc[(jump.currency == "USD") & (jump.date == jump.date.max()), "rate_per_eur"] = 2.0
    with pytest.raises(ContractError, match="implausible daily jumps"):
        check_ecb(jump)
    with pytest.raises(ContractError, match="core currencies missing"):
        check_ecb(ecb[ecb.currency != "INR"])


def test_er_contract():
    check_er_api(ER)
    bad = copy.deepcopy(ER)
    bad["rates"]["BDT"] = 0.01
    bad["base_code"] = "EUR"
    with pytest.raises(ContractError) as e:
        check_er_api(bad)
    assert "BDT" in str(e.value) and "base_code" in str(e.value)


def test_calendar_fill_is_flagged_and_bounded(ecb, tmp_path):
    save_snapshot(tmp_path, ER)
    m = build(ecb, load_snapshots(tmp_path))
    usd = m["fact"][m["fact"].currency == "USD"].set_index("date")
    assert bool(usd.loc["2026-11-28", "is_filled"]) and usd.loc["2026-11-28", "rate_per_eur"] == usd.loc["2026-11-27", "rate_per_eur"]  # Saturday
    assert bool(usd.loc["2026-11-26", "is_filled"])  # the holiday in the fixture
    assert not bool(usd.loc["2026-11-27", "is_filled"])
    cyp = m["fact"][m["fact"].currency == "CYP"]
    assert cyp.date.max() < pd.Timestamp("2026-11-30")  # a discontinued currency is never filled forward to today
    assert not m["dim"].set_index("currency").loc["CYP", "active"]


def test_derived_bdt_uses_latest_ecb_usd_on_or_before(ecb, tmp_path):
    save_snapshot(tmp_path, ER)
    m = build(ecb, load_snapshots(tmp_path))
    bdt = m["fact"][m["fact"].currency == "BDT"].iloc[0]
    usd_last = ecb[ecb.currency == "USD"].sort_values("date").iloc[-1].rate_per_eur
    assert bdt.rate_per_eur == pytest.approx(121.4 * usd_last)
    assert m["reconciliation"]["abs_diff_pct"].max() < 1.0


def test_cross_rates_are_consistent():
    per_eur = {"USD": 1.05, "BDT": 127.47, "GBP": 0.835}
    usd = cross(per_eur, "USD")
    assert usd["EUR"] == pytest.approx(1 / 1.05) and usd["BDT"] == pytest.approx(127.47 / 1.05)
    bdt = cross(per_eur, "BDT")
    assert bdt["USD"] * usd["BDT"] == pytest.approx(1.0)


def test_snapshot_store_is_idempotent(tmp_path):
    assert save_snapshot(tmp_path, ER) is True
    assert save_snapshot(tmp_path, ER) is False
    assert len(list((tmp_path / "er_api").iterdir())) == 1


def test_end_to_end_api(tmp_path):
    stats = run(tmp_path / "store", tmp_path / "site", ECB, FIX / "er_api.json")
    api = tmp_path / "site" / "api" / "v1"
    latest = json.loads((api / "latest.json").read_text())
    assert latest["base"] == "EUR" and "BDT" in latest["rates"] and "CYP" not in latest["rates"]
    usd = json.loads((api / "latest" / "USD.json").read_text())
    assert usd["rates"]["EUR"] == pytest.approx(1 / latest["rates"]["USD"]["rate"], rel=1e-5)
    hist = json.loads((api / "history" / "USD.json").read_text())
    assert len(hist["data"]) == 15  # observed business days only, no filled values in history
    assert len(list((api / "daily").glob("*.json"))) == 15
    assert (tmp_path / "site" / "downloads" / "fact_rate.parquet").exists()
    assert stats["reconciliation_breaches_over_2pct"] == 0
