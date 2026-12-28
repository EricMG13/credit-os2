# Measurements · 30 November 2026

Stage 3 timings started from sealed refactor revision `7fb40772add1510580b35aac7a97d9b87a88f7bc`. The checked sample windows began and ended without another test suite active. Timing statistics use a median and inclusive interquartile range. Python and scoped CI suites use five serial samples after a warm-up. The browser uses three new Chrome 158.0.8127.88 contexts per route on the offline synthetic Northbridge fixture. Raw samples, the exact harness and build manifests are retained in ignored sweep evidence.

## Production workload baselines

| Dimension | Median | IQR | Fixture and scope |
|---|---:|---:|---|
| Coverage response computation | 0.3435 ms | 0.0143 ms | 24 runs of one synthetic issuer. 22,526 response bytes with a stable payload digest. |
| Coverage date-counting work | 1,312 as-of reads | 0 | A 24-run synthetic issuer with ties and missing dates. Five runs agreed on the count. |
| Coverage ordinary response computation | 0.0627 ms | 0.0007 ms | Two issuers with one run each. 6,391 response bytes with a stable payload digest. |
| Credit Snapshot content assembly | 9.9397 ms | 0.6266 ms | Fixed synthetic handoffs and context, measured before workbook export. |
| Isolated CP-DR PDF extraction | 131.1955 ms | 4.1969 ms | Twelve local synthetic pages and verified text. |
| Tesseract OCR | 1,100.9751 ms | 9.8365 ms | Two synthetic pages through the installed local rasterizer and OCR. |
| Library route ready | 134.729 ms | 13.745 ms | Published issuer row appears in cold Chrome contexts. |
| Library Quick jump dialog | 40.929 ms | 2.823 ms | Click to visible dialog with combobox focus. |
| Coverage route ready | 148.811 ms | 2.187 ms | Coverage heading and populated view switcher. |
| Coverage LCP | 164 ms | 8 ms | Browser PerformanceObserver. |
| Built HTML, CSS and JS | 4,497,978 raw bytes / 1,309,266 gzip-9 bytes | 0 | Two builds on the same sealed source. Asset bytes and hashes were identical. |

Library LCP did not have three usable samples. Interaction-to-dialog time is a local diagnostic. Browser retained JavaScript heaps varied across contexts and are available as diagnostics, with no deterministic heap baseline claim.

## Scoped CI workloads

| Dimension | Median | IQR | Scope |
|---|---:|---:|---|
| Pytest | 6.385 s | 0.220 s | Coverage and real synthetic scheduler export, 46 tests. Each run retained the 25 slowest test durations. |
| Vitest | 4.093 s | 0.162 s | Forecast Path, Cash, Breaks and Coverage Patterns, with two workers. |

## Qualification

The Coverage history date-counting candidate targets deterministic read count and is evaluated against identical JSON, date ordering, absent dates and ordinary response timing. Runtime observations stand for the fixtures and machine above. Browser, bundle, OCR and CI readings do not establish a separate accepted optimization without their own matched qualifying candidate.

## PERF-001 disposition

The author's two isolated work-count checks each read 48 as-of values versus 1,312 at baseline, a 96.34% reduction. Independent review confirmed stable sorting, newest facts, missing dates and repeated object identity in the trial. Other test suites repeatedly started inside the coordinator's matched measurement windows. The recovery sampler discarded affected captures and exhausted its final wait before the protected latency set could complete. The trial was reverted. Kept application bytes and assets are from the Stage 2 tree. No performance improvement is claimed.

## Stage 5 replay

The final code revision `a1faf4d3eb329bdc8779ea091fbca284f4def185` has the exact Stage 2 tree. The clean build reproduced every measured HTML, CSS and JS asset byte for byte. Totals remained 4,497,978 raw bytes and 1,309,266 gzip-9 bytes. The Stage 3 timings apply to that same source tree.
