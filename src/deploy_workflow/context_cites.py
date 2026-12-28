"""Alias of ``deploy_vii.context_cites``, where this module moved.

The engine layer, ``deploy_vii``, must not import this package (``.importlinter``). This name is
the same module object, so imports, monkeypatches and references through
``deploy_workflow.context_cites`` keep working.
"""

import sys

from deploy_vii import context_cites as _moved
from deploy_vii.context_cites import (
    CITED_ARRAYS,
    STALE_DAYS,
    UNREADABLE,
    ContextTextError,
    cite,
    cite_all,
    context_text,
    value_offsets,
)

__all__ = [
    "CITED_ARRAYS",
    "STALE_DAYS",
    "UNREADABLE",
    "ContextTextError",
    "cite",
    "cite_all",
    "context_text",
    "value_offsets",
]

sys.modules[__name__] = _moved
