"""Publish a checked CP-OS snapshot for the connected issuer library.

uv run python apps/issuer-library/update_library.py [--workspace FOLDER]
"""

import sys

from deploy_workflow.update_library import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
