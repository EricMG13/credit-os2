"""Static checks for the shared purpose-print hierarchy. Browser proof is separate."""

import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "web/src/pages/connected/export/reportExport.css"


def test_print_brand_weight_stays_within_the_display_family():
    css = CSS.read_text()
    brand = re.search(r"\.report-export-brand\s*\{([^}]+)\}", css)
    assert brand
    weight = re.search(r"font:\s*(\d+)\s", brand[1])
    assert weight
    assert int(weight[1]) <= 600


def test_print_decision_heading_is_larger_than_supporting_headings():
    css = CSS.read_text().split("@media print", 1)[1]
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    sizes = {}
    for selectors, body in rules:
        size = re.search(r"font(?:-size)?:\s*(?:\d+\s+)?(\d+(?:\.\d+)?)pt", body)
        if size:
            for selector in selectors.split(","):
                sizes[selector.strip()] = float(size[1])
    assert sizes[".report-export-paper h2"] > sizes[".report-export-paper h3"]
