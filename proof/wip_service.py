"""Serve disposable, offline fixtures to the connected browser job. No scheduler or feed loop."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from deploy_workflow import library_index, method_scripts, update_library
from deploy_workflow.accounts import store
from deploy_workflow.signal import issuers
from deploy_workflow.signal import store as signal_store
from react_frontend import make_server
from tests.library_fixtures import make_run, rewrite_completion

VALUATION_RUN = "synthetic-method-proof"
VALUATION_ISSUER = "Synthetic Valuation Fixture"
BOND = """## Findings

### Bottom line
The synthetic par bond yields 6.00%, or 200 bps over the selected 4.00% benchmark.

### Convention lock
Day count: ACT/365F
Compounding: semi-annual
Settlement: coupon-date

### T3E.1 — Instrument and Market Source Register
| security_id | issuer | currency | coupon | maturity/call | seniority | source | timestamp | \
quote_type | freshness |
|---|---|---|---|---|---|---|---|---|---|
| BOND-PAR | Synthetic Valuation Fixture | USD | 6.00% | 5.0y | Senior | Synthetic tape | \
2025-06-15 | mid | Fresh |

### T3E.2 — Market Snapshot
| security_id | bid/mid/ask or evaluated price | yield | spread/OAS/DM | duration | benchmark \
| observation ID |
|---|---|---|---|---|---|---|
| BOND-PAR | 100.00 | YTM 6.00% / YTW 6.00% | 200 bps | — | Treasury 4.00% | SYN-1 |

## Gaps
Duration was not supplied.
"""
PEERS = """## Findings

### T4.10 — Implied EV
| Method | Multiple Source/Value | Borrower Metric | Low (USD m) | Median (USD m) | High (USD m) |
|---|---|---|---|---|---|
| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA 100 | 200 | 420 | 700 |
| Precedent M&A TV/EBITDA (T4.9) | T4.6 | EBITDA 100 | 300 | 450 | 800 |
"""
RECOVERY = """## Findings

### Bottom line
At the alternative USD 450m enterprise value, USD 20m goes to administrative claims, USD 300m \
to the TLB, USD 130m to Senior Notes and USD 0m to equity. Senior Notes recover 65% of their \
USD 200m claim and remain the fulcrum.

### Recovery waterfall
| Line | Amount | Low | Base | High | Currency | Scale |
|---|---|---|---|---|---|---|
| Enterprise value | — | 200 | 420 | 700 | USD | m |
| EV multiple | — | 2.0x | 4.2x | 7.0x | — | — |
| EV metric | — | 100 | 100 | 100 | USD | m |
| EV basis | — | CP-1C T4.10 EV/EBITDA | CP-1C T4.10 EV/EBITDA | CP-1C T4.10 EV/EBITDA | — | — |
| Cost: Administrative claims | 20 | — | — | — | USD | m |
| Claim: TLB | 300 | 60.0% | 100% | 100% | USD | m |
| Claim: Senior Notes | 200 | 0% | 50.0% | 100% | USD | m |
| Fulcrum | — | TLB | Senior Notes | None | — | — |
| Residual to equity | — | 0 | 0 | 180 | USD | m |
| Alternative EV sensitivity | — | — | Precedent EV USD 450m leaves fulcrum unchanged (Senior \
Notes). | — | — | — |

## Gaps
The debt priority and valuations are synthetic assumptions.
"""


def publish_valuation(root: Path) -> str:
    """Build the existing stand-in delivery layout, retain real script records and publish it."""
    answers = {"CP-1C": PEERS, "CP-3": RECOVERY, "CP-3D": BOND}
    engine = root / "_engine"
    run = make_run(
        engine,
        VALUATION_RUN,
        issuer_id="synthetic-valuation",
        issuer_name=VALUATION_ISSUER,
        as_of="2025-06-15",
        modules=tuple(answers),
        answers=answers,
        selection="explicit",
        case_kind="synthetic",
        execution="synthetic",
        settled=(),
        report_page=False,
    )
    rewrite_completion(run, lambda value: value.update(execution="synthetic"))
    for module in ("CP-3", "CP-3D"):
        (response,) = (run / "requests" / module).glob("*/1.response.md")
        upstream = {"CP-1C": PEERS.encode()} if module == "CP-3" else {}
        record = method_scripts.record(module, response.read_bytes(), upstream)
        if not record:
            raise ValueError(f"{module} produced no script checks")
        response.with_name("1.method-checks.json").write_text(json.dumps(record), encoding="utf-8")
    (entry,) = update_library.update_library(engine).runs
    modules = {module["id"]: module["execution"] for module in entry["modules"]}
    if (entry["case_kind"], entry["executionMode"]) != ("synthetic", "synthetic"):
        raise ValueError("valuation case and execution must both be synthetic")
    if modules != dict.fromkeys(answers, "Synthetic"):
        raise ValueError("valuation modules must all be labelled Synthetic")
    return json.dumps(
        {
            "case_kind": entry["case_kind"],
            "execution": entry["executionMode"],
            "modules": modules,
            "admission": "Fixture-only. Hand-authored synthetic responses; no model execution.",
        }
    )


def serve_fixture(root: Path, accounts: Path, provenance: str | None = None) -> None:
    with make_server(
        root, environ={}, accounts_dir=accounts, local_user="Synthetic Analyst"
    ) as srv:
        thread = threading.Thread(target=srv.serve_forever)
        thread.start()
        try:
            print(f"http://127.0.0.1:{srv.server_port}", flush=True)
            if provenance is not None:
                print(provenance, flush=True)
            for command in sys.stdin:
                if command.strip() != "disable":
                    raise ValueError("unknown proof command")
                with closing(store.open_db(accounts, create=False)) as db:
                    store.disable_account(db, 1)
                print("disabled", flush=True)
        finally:
            srv.shutdown()
            thread.join()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("signal", "valuation"))
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wip-") as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        if args.mode == "signal":
            # Startup republishes the run folders. Preserve the browser job's finished admission
            # records on this separate root so the primary scheduler keeps its own lock.
            engine = root / "_engine"
            shutil.copytree(args.workspace / "_engine/runs", engine / "runs")
            (engine / "state").mkdir()
            for record in (args.workspace / "_engine/state").glob("*.json"):
                shutil.copy2(record, engine / "state" / record.name)
            with closing(signal_store.open_db(root)) as db:
                issuer = issuers.Form("Northbridge Synthetic Group")
                issuers.add_issuer(db, issuer, "Synthetic Analyst")
            serve_fixture(root, Path(tmp) / "accounts")
        else:
            # This disposable valuation subprocess admits only its hand-authored synthetic runs.
            # Keep the exemption in force for the server's second assembly at startup as well.
            with patch.object(library_index, "ANSWERED", frozenset({"synthetic"})):
                provenance = publish_valuation(root)
                serve_fixture(root, Path(tmp) / "accounts", provenance)


if __name__ == "__main__":
    main()
