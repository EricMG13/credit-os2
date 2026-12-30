"""Current store schemas for Phase 7 restores, built on AE8's original fixtures."""

from pathlib import Path

from test_ae8_storage_isolation_backup_answer_key import _make_nine, _rows, _Zones

from deploy_workflow.inbox.layout import Layout
from react_frontend import _open_iq, market


def make_current_stores(base: Path) -> _Zones:
    zones = _make_nine(base)
    market.Desk(zones.root)._connect().close()
    assert _open_iq(zones.accounts_dir, Layout(zones.root), None)[1] is not None
    for previous in zones.accounts_dir.glob("iq.db.before-*"):
        previous.unlink()
    _rows(zones.files()["iq.db"], "PRAGMA journal_mode=DELETE", "rw")
    return zones
