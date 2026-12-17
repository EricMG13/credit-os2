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
import contextlib
import os
import sys
import tempfile
from pathlib import Path

from deploy_workflow import (
    credit_snapshot,
    credit_snapshot_html,
    credit_snapshot_payload,
    library_index,
)
from deploy_workflow import reference_portfolios as rp


def _link(path: Path) -> bool:
    # `is_junction` is new in Python 3.12.
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _stores(run_dir: Path, standing_root: Path | None) -> list[rp.Store]:
    if _link(run_dir) or not run_dir.is_dir():
        raise ValueError(f"{run_dir} is not a run folder (a link or a missing folder)")
    resolved = run_dir.resolve()
    root = standing_root or resolved.parent.parent / "reference_portfolios"
    stores = [rp.Store(root)]
    own = root / "runs" / resolved.name
    if _link(own):
        raise ValueError(f"{own} is a link and is not followed")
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


def _write(out: Path, text: str) -> None:
    """Write `text` to `out` through a sibling temporary file; a link at `out` or as its folder is
    refused, so no other file is overwritten."""
    for path in (out, out.parent):
        if _link(path):
            raise ValueError(f"{path} is a link and is not written through")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="\n", dir=out.parent, delete=False
    ) as handle:
        temp = Path(handle.name)
        try:
            handle.write(text)
            handle.flush()
        except BaseException:
            with contextlib.suppress(OSError):
                handle.close()
            with contextlib.suppress(OSError):
                temp.unlink()
            raise
    try:
        os.replace(temp, out)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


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
        _write(args.out, text)
    except (library_index.Refused, ValueError, TypeError, OSError) as error:
        print(f"credit_snapshot_preview: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
