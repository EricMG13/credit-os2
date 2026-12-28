"""``python -m deploy_workflow.run_start``: start the run-start service."""

import sys

from deploy_workflow.run_start.service import main

if __name__ == "__main__":
    sys.exit(main())
