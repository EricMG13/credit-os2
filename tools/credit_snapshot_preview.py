"""Write a finished run's interactive Credit Snapshot as one standalone HTML file.

    uv run python tools/credit_snapshot_preview.py <run_dir> <out.html>
        [--standing-root DIR] [--assets-dir DIR] [--public-dir DIR]

The run folder is read through `credit_snapshot.load_run` (which refuses a run that is not
finished and verified), shaped by `credit_snapshot_payload.build_payload` and drawn by
`credit_snapshot_html.render_html`. The standing reference portfolios default to
`<run_dir>/../../reference_portfolios` (the shared root's `_engine` folder); the run's own store
is added when its folder exists. Exit 0 on success; exit 2 with one line on stderr when the run
folder is refused or unreadable, or a built asset is missing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from deploy_workflow import (
    credit_snapshot,
    credit_snapshot_html,
    credit_snapshot_payload,
    library_index,
)
from deploy_workflow import reference_portfolios as rp


def _stores(run_dir: Path, standing_root: Path | None) -> list[rp.Store]:
    root = standing_root or run_dir.parent.parent / "reference_portfolios"
    stores = [rp.Store(root)]
    own = root / "runs" / run_dir.name
    if own.is_dir():
        stores.append(rp.Store(own))
    return stores


def render(
    run_dir: Path,
    *,
    standing_root: Path | None = None,
    assets_dir: Path | None = None,
    public_dir: Path | None = None,
) -> str:
    """The standalone page for the run folder; raises what the readers raise."""
    run = credit_snapshot.load_run(run_dir, _stores(run_dir, standing_root))
    payload = credit_snapshot_payload.build_payload(credit_snapshot.gather(run))
    return credit_snapshot_html.render_html(payload, assets_dir=assets_dir, public_dir=public_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--standing-root", type=Path, default=None)
    parser.add_argument("--assets-dir", type=Path, default=None)
    parser.add_argument("--public-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        text = render(
            args.run_dir,
            standing_root=args.standing_root,
            assets_dir=args.assets_dir,
            public_dir=args.public_dir,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
    except (library_index.Refused, OSError) as error:
        print(f"credit_snapshot_preview: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
