"""python -m pipeline.run --store store --site _site [--ecb-fixture F --er-fixture F]"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from pipeline import sources
from pipeline.contract import check_ecb, check_er_api
from pipeline.model import build, load_snapshots
from pipeline.publish import publish


def save_snapshot(store: Path, payload: dict) -> bool:
    day = datetime.fromtimestamp(payload["time_last_update_unix"], UTC).date().isoformat()
    path = store / "er_api" / f"date={day}" / "snapshot.json"
    body = json.dumps({k: payload[k] for k in ("time_last_update_unix", "base_code", "rates")}, sort_keys=True)
    if path.exists() and path.read_text() == body:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return True


def run(store: Path, site: Path, ecb_fixture: Path | None = None, er_fixture: Path | None = None) -> dict:
    ecb = sources.load_ecb_fixture(ecb_fixture) if ecb_fixture else sources.fetch_ecb()
    check_ecb(ecb, min_rows=50 if ecb_fixture else 100_000)
    er = sources.load_json(er_fixture) if er_fixture else sources.fetch_er_api()
    check_er_api(er)
    new_snapshot = save_snapshot(store, er)
    m = build(ecb, load_snapshots(store))
    stats = {"new_secondary_snapshot": new_snapshot, "run_at": datetime.now(UTC).isoformat(timespec="seconds"), **m["stats"]}
    stats.update(publish(m, site, stats))
    big = m["reconciliation"][m["reconciliation"]["abs_diff_pct"] > 2.0]
    stats["reconciliation_breaches_over_2pct"] = int(len(big))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default="store")
    ap.add_argument("--site", default="_site")
    ap.add_argument("--ecb-fixture")
    ap.add_argument("--er-fixture")
    a = ap.parse_args()
    print(json.dumps(run(Path(a.store), Path(a.site), Path(a.ecb_fixture) if a.ecb_fixture else None,
                         Path(a.er_fixture) if a.er_fixture else None), indent=1, default=str))
