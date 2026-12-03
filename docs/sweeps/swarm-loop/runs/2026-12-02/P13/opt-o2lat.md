# opt-o2lat: offline latency (P13-research)
HEAD 755cd9742b2aa6030c501d4b7ab754f492ebdc76. Harness: in-process, fixtures imported from the tests, 1 warm-up then K=5 runs (n calls per run, mean ms per call), median and IQR (P75-P25).

| workload | n/run | median ms | IQR ms |
|---|---|---|---|
| pdf_extract.extract_pdf_text, 1 page (real subprocess) | 3 | 114.63 | 0.41 |
| same, 20 pages (7.9 KB) | 3 | 114.88 | 0.48 |
| weblookup.web_handoff_issues (test fixture) | 500 | 0.2145 | 0.0214 |
| same, +300 cited lines | 200 | 2.44 | 0.24 |
| weblookup.known_pages (1 page) | 200 | 0.0607 | 0.0057 |
| DepthTracker.check_handoff (fixture) | 500 | 0.1216 | 0.0082 |
| same, +400 table rows | 200 | 0.366 | 0.013 |
| review.research_issues (3 answers) | 500 | 0.0958 | 0.0031 |
| tables.compose (1 question) | 500 | 0.190 | 0.0045 |
| tables.dossier_input | 500 | 0.0482 | 0.0030 |
| dossier.render_dossier (tables fixture / dossier fixture) | 500 | 0.375 / 0.132 | 0.028 / 0.003 |

PDF cost breakdown (child process): bare interpreter ~14 ms; `import deploy_workflow.research.pdf_extract` ~24 ms (stdlib only: argparse, subprocess, dataclasses/inspect, typing; package __init__ files are docstring-only); `import pypdf` ~46-73 ms (its eager `cryptography` provider import is ~half); parse of 1 vs 20 pages is not measurable (114.6 vs 114.9 ms). So per-PDF latency is fixed spawn + import cost.

Every pure handoff-path function is under 3 ms even on a 300-line handoff, against a research run measured in minutes of model time; no 10% gain there is observable by a user.

Candidates: 0.
- Child start-up trimming (lazy argparse/dataclasses in the worker): at most ~10 ms of 115 (<10%), in the PDF sandbox (trust boundary, risk 5): score <= 2x2/5 < 2.0. Dropped.
- pypdf/cryptography import: third-party, outside OWNED. Dropped.
- Pure hot paths: nothing to attribute above noise; no probes written.

Not verified: wall-clock on a Windows/Mac host; PDFs larger than 8 KB or image-heavy (parse time may then dominate); real retained-run handoffs (only test-built fixtures); the 2 skipped Windows Job Object paths; end-to-end run latency including model calls.
