"""Quality loop F-DLV1-008: a run's custom portfolio keeps the asset type declared for it.

The set is made as the run start page makes it (`run_start/reference_portfolio.py`: `custom` with
the declared type, `read_portfolio_files`, saved to the run's own store). Methodology section 7: a
custom portfolio takes the asset type declared for it, or both when none is declared. The holdings
are synthetic.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import credit_snapshot_case as cs

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod
from deploy_workflow import reference_portfolios as rp

HOLDINGS = (
    b"Borrower,Instrument,Rating,Par,Market Value,Margin\n"
    b"Basil Fictional Ltd,Term Loan B,B2,1000000,990000,375\n"
)


def test_custom_portfolio_declared_asset_type(tmp_path: Path) -> None:
    built = cs.build_case(tmp_path, cs.CASES["full"])
    reference = rp.custom("Desk loans", key="custom", asset_type="loan")
    stored = rp.read_portfolio_files(
        {"holdings.csv": HOLDINGS},
        reference=reference,
        stored_at=datetime(2026, 3, 22, 9, 0, tzinfo=UTC),
    )
    assert [p.asset_type for p in stored.positions] == ["loan"]
    built.stores.run.save(stored)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    (view,) = [v for v in snapshot.references if v.key == "custom"]
    assert view.eligible == ("loan",)
    payload = payload_mod.build_payload(snapshot)
    # The eligible types the report draws for the set (the workbook's Matrix `Type n` cells).
    (drawn,) = [p for p in payload["recommendations"]["portfolios"] if p["key"] == "custom"]
    assert drawn["eligible"] == ["loan"]
