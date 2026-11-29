"""Transitional alias for ``deploy_workflow.credit_os.handoff_fields`` (removed in Slice 5B-2)."""

import importlib
import sys

sys.modules[__name__] = importlib.import_module("deploy_workflow.credit_os.handoff_fields")
