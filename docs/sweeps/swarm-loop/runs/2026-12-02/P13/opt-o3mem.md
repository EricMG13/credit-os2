# opt-o3mem: memory (P13-research)
HEAD 613582a6eefe76bc6da39102a39783261cd4cb4e. Harness: tracemalloc (peak via reset_peak; retained = current after gc.collect), fixed synthetic fixtures built under a temp run dir (index row + body file as the tests' `_index_row` writes them), second (warm) run reported; cold first run is ~40-130 KB higher (one-off caches). Two identical warm runs agree to +-8 bytes (tracemalloc bookkeeping); compare in whole KB.

## Baseline (deterministic, bytes)
| workload | retained | peak |
|---|---|---|
| known_pages, 1 text page 2,000,000 chars | 2,002,986 | 6,011,122 |
| known_pages, 1 html page (2.07 MB body -> 2.0M chars) | 2,003,222 | 10,113,280 |
| known_pages, 1 PDF sidecar 2,000,000 chars | 2,003,106 | 4,011,937 |
| known_pages, 5 text pages x 400k | 2,007,351 | 2,808,964 |
| known_pages, 1 JSON body 1.56 MB | 1,469,586 (after gc) | 23,245,201 |
| pages_from JSON 308,900 B / 1,248,900 B / 3,674,400 B | 0.42 M / 1.70 M / 2.01 M | 4.53 M / 18.21 M / 36.41 M |
| web_handoff_issues vs one 2M-char known page (text / html / pdf) | (cache holds one normalised copy) | 19,519,453 / 19,992,139 / 19,519,421 |
| pdf_extract._map_result parent side, 2M-char child output | 2,000,448 | 4,008,150 |
Not attributable: pdf parent side peak is exactly 2x the text (file text + parsed str); streaming would not beat that (json needs the whole str). known_pages/pages_from for text/html/pdf is 2-5 copies of one 2 MB page, transient; html peak is HTMLParser's text pieces (inherent without a streaming parser). Dropped. Dossier/tables compose and manifest intake hold only kilobytes (the retained-page text is the only multi-MB object in OWNED); not profiled further.

## Candidate A: `_norm_text` splits a whole retained page into one str per word
weblookup.py:1746-1748 `" ".join(text.split()).translate(_APOSTROPHES)`, reached for a cited page through `_Handoff.text` (1978-1980, memoised per sid), the quote/figure check inside web_handoff_issues. A 2M-char page of ~10-char words makes ~300k word strings (~16 MB) live at once.
- Before/after (web_handoff_issues, peak): text 19,519,453 -> 4,045,044 (-79%); html 19,992,139 -> 4,025,292 (-80%); pdf 19,519,421 -> 4,045,012 (-79%). Repeat run identical to +-8 B.
- Score: Impact 5 x Confidence 3 / Risk 5 = 3.0 (risk 5 taken conservatively: it is the cited-quote verification normaliser; the diff does not change a character of output, equality below).
- Trial (temp copy /tmp/o3/copy, not the real tree): page text over 65,536 chars is normalised in windows cut at the next whitespace; shorter text (every cell, quote and row) takes the old line unchanged.
```
+_NORM_WINDOW = 65_536
+_SPACE = re.compile(r"\s")
+
+
 def _norm_text(text: str) -> str:
     """Whitespace runs as one space and every apostrophe form (straight, curly) as ``'``."""
-    return " ".join(text.split()).translate(_APOSTROPHES)
+    if len(text) <= _NORM_WINDOW:
+        return " ".join(text.split()).translate(_APOSTROPHES)
+    # A page of millions of characters: ``split`` would hold every word as its own string at once
+    # (about ten times the page). Windows cut at whitespace give the same text word by word.
+    pieces: list[str] = []
+    start = 0
+    while start < len(text):
+        gap = _SPACE.search(text, start + _NORM_WINDOW)
+        end = gap.start() if gap else len(text)
+        piece = " ".join(text[start:end].split())
+        if piece:
+            pieces.append(piece.translate(_APOSTROPHES))
+        start = end
+    return " ".join(pieces)
```
- Equivalence: old vs new `_norm_text` equal on 150 random mixed-whitespace/apostrophe strings, 12 random 30k-60k-token texts above the window (unicode spaces \x1c, NBSP, EM SPACE, ideographic space, CR LF, leading/trailing space) and edge cases (empty, all-space, a 200k word, a word of exactly 65,535/65,536 chars). Section + importer tests in the copy: 933 passed, 2 skipped (same two Windows Job Object skips).
- Guard test: build a 2,000,000-char known page, call web_handoff_issues under tracemalloc, assert peak < 8 MB (or < 3x page chars) and `_norm_text(big) == " ".join(big.split()).translate(...)`. No wall clock.
- Probe: probes/o3mem-norm-text-peak.probe (exit 1 at BASE: 19.5 MB; exit 0 in the trial copy: 4.05 MB; target <= 8,000,000).

## Candidate B: `_indented_json` keeps one str per token until the 2M bound
weblookup.py:630-643. `iterencode(indent=2)` yields tiny strings; the list holds up to 2M chars of them (~50 B object overhead each) before it either joins or falls back to compact. Reached by pages_from for retained JSON (SEC facts etc., body up to 5 MB).
- Before/after (pages_from, peak): 308,900 B body 4,525,085 -> 2,659,843 (-41%); 1,248,900 B 18,211,773 -> 10,694,394 (-41%); 3,674,400 B (falls back to compact) 36,414,642 -> 28,518,331 (-22%); 3.77 MB 36.95 M -> 29.13 M (-21%). Retained unchanged. The residual is `json.loads` of the body (inherent).
- Score: Impact 5 (>=35% on bodies up to ~1.5 MB; 4 above) x Confidence 3 / Risk 3 (shared helper, output identical) = 5.0.
- Trial diff (temp copy): join each run of 512 chunks into one str:
```
+_JSON_RUN = 512
+
+
 class _TooLong(Exception):
@@ def _indented_json
-    chunks: list[str] = []
+    merged: list[str] = []  # joined runs of chunks: one str per run, not one per token
+    run: list[str] = []
@@
-            chunks.append(chunk)
+            run.append(chunk)
+            if len(run) >= _JSON_RUN:
+                merged.append("".join(run))
+                run.clear()
@@
-    return "".join(chunks)
+    merged.extend(run)
+    return "".join(merged)
```
- Equivalence: pages_from output identical before/after for 13 documents (empty, 1, 511, 512, 513, 1025, 20k, 60k rows, nested, scalars, non-ASCII). Tests as above (933 passed, 2 skipped).
- Guard test: pages_from of a 20,000-row JSON body under tracemalloc, assert peak < 12 MB (or < 10x text chars) plus the existing output assertions. No wall clock.
- Probe: probes/o3mem-indented-json-peak.probe (exit 1 at BASE: 18.2 MB; 0 in the trial: 10.7 MB; target <= 12,000,000).

## Dropped
- pdf_extract parent side (2x text, minimal). known_pages join of slices (transient, below pages_from peak). HTML parse peak (HTMLParser pieces; needs a streaming rewrite, no leaf fix). Each needed one measurement only; none reached 15%.

Not verified: real retained-run pages and real EDGAR JSON (fixtures are synthetic text/JSON); peak with several large pages cited in one handoff (the _Handoff.texts cache keeps one normalised copy per cited page, so retained heap is unchanged by A); Windows/Mac allocator behaviour; the full (slow) suite and the other importer tests outside the 11 files run in the copy; manifest intake and dossier/tables compose memory (only kilobyte-scale, not profiled); the real tree is untouched, and a Risk 5 reading of candidate A's quote-check path was not independently reviewed.
