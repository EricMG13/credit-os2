"""Run the connected service with a synthetic, network-disabled engine child."""

import argparse
import os
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from unittest.mock import patch

from proof import DUMMY_KEY, launcher_command


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)

    if args.root.exists() and (not args.root.is_dir() or any(args.root.iterdir())):
        parser.error("the synthetic proof requires an empty, separate run root")

    from deploy_workflow.inbox import runs
    from react_frontend import serve

    # The child validates the Copilot launch flags, then replaces complete with a canned reply.
    os.environ["COPILOT_GITHUB_TOKEN"] = DUMMY_KEY
    os.environ["COPILOT_CLI_PATH"] = str(Path(__file__).resolve())
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "COPILOT_USE_GH_LOGIN",
    ):
        os.environ.pop(key, None)

    proof_keys = frozenset(key for key in os.environ if key.startswith("CREDIT_OS_PROOF_"))
    proof_environment = partial(runs.child_environment, extra_keys=proof_keys)
    try:
        with patch.object(runs, "child_environment", proof_environment):
            serve(
                args.root,
                web=args.web,
                port=args.port,
                launcher=launcher_command(),
                synthetic=True,
            )
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
