# opt-o1tcp: test critical path (P13-research)
HEAD 5ccf2e783f810c437e1d4941057f09ddcaaba6bd, section + importer tests, `-m "not live and not browser and not slow"`.
Result: 1163 passed, 2 skipped (Windows Job Object).
Warm-up 1 + K=5 wall (s): 11.81, 12.37, 12.28, 12.44, 12.53 -> median 12.37, IQR ~0.16 (P25 12.28, P75 12.44).
Pytest-reported: 11.28, 11.87, 11.93, 12.03, 11.76. Collection alone: ~2.4 s.
Slowest test 0.40 s; top-25 sum 4.3 s (mixed owned/importer). A 15% gain needs >= 1.85 s.
Slowest owned: test_cpdr_open_fetch_pdf.py real-subprocess PDF tests (0.40/0.36/0.34/0.25 s), time is pypdf build + child spawn,
the sandbox under test (trust boundary, risk 5); sanitise_reason test cost is test-side PDF construction, not product code.
No sleep or timeout in OWNED product code on a test path. Candidates: 0.
