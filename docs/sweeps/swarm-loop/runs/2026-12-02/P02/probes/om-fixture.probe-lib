"""CP-1 + CP-2G fixture for the om finder (built from tests/test_cpos_periods.py)."""
"""Measurement harness (om): timing K=5 after 1 warm-up, tracemalloc, call counts. Offline."""
import json, sys
import test_cpos_periods as tp
DATES = """
| Period | Start | End |
| --- | --- | --- |
| FY2024 | 2024-01-01 | 2024-12-31 |
| FY2023 | 2023-01-01 | 2023-12-31 |
| 9M 2025 | 2025-01-01 | 2025-09-30 |
| 9M 2024 | 2024-01-01 | 2024-09-30 |
| Q3 2025 | 2025-07-01 | 2025-09-30 |
| Q3 2024 revised | 2024-07-01 | 2024-09-30 |
"""
CP1 = ("## Findings\n\n" + tp.CP1 + "\n" + DATES).encode()
HAND = tp.named_block(years=[{"year": 2025 + i, "start": f"{2025 + i}-01-01", "end": f"{2025 + i}-12-31"} for i in range(3)]).encode()
