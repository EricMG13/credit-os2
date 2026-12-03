## V2-live swarm sweep: optimization

Section V2-live (`src/deploy_vii/{bindings,live,model}/*.py`, `execution.py`), base 930f567, kind start d6f16754d.

**Stop state: Blocked (round cap).** Four rounds, every lens run. Rounds 2–4 were confirm rounds and each found a new valid Medium. All seven Medium rows were fixed, regressed and reviewed.

### Changes (production: 60 lines in `live/schema.py` and `model/dates.py`)
- `fix(V2): V2-O01` (40426d240): `normalise` builds the model schema once.
- `fix(V2): V2-O02` (4b47fbae7): `iso_date` parses each date string once (bounded cache).
- `fix(V2): V2-O03` (bf55d4a3f, 0609b1f1a): `too_deep` strips strings with one possessive regex and counts brackets only; memory stays flat.
- `fix(V2): V2-O08` (13c55f04c): one `model_json_schema()` per model class (bounded private cache); `strict_copy` still deep-copies.
- `fix(V2): V2-O09` (79869b32e): `_Walker.fill` skips scalar leaves.
- `fix(V2): V2-O11` (682907562): `exact_json` uses json's own string encoders, byte-identical.
- `fix(V2): V2-O10` (9dc0c618c): `marked_fields.visit` skips scalar leaves. Its guard test was compacted to keep the kind within its 800-line cap (6e760c5c4).

Every change has a deterministic guard (a work count or memory bound, no wall-clock assertion) and outputs pinned to literals from the unfixed code.

### Measured (FinancialReview payload, K=5 after warm-up, base against HEAD)
- `normalise` x50: 2131 ms (IQR 84) -> 500 ms (IQR 24), -77%.
- `marked_fields` x50: 795 ms (IQR 75) -> 273 ms (IQR 35), -66%.
- `exact_json`: -53% (measured at fix time).
- fill calls: 11,208 -> 2,905. Visit calls: 10,558 -> 2,905.

### Register (12 rows)
- Medium 7, all fixed.
- Low 3, open: O06, O07, O12.
- Info 2, deferred: O04 (below the threshold, trust boundary) and O05 (cross-section).

### Checks (tree 6e760c5c4)
- Section tests: 423 passed (known failure deselected), exit 0.
- Quality gate: `--checks code --base 930f567` 0, `--checks imports` 0, `--checks security` 0.
- `tests/test_repo_rules.py`: 33 passed.
- Fast suite in 6 shards: 4 failures, all container-only and identical on base (no IPv6, runs as root).
- Protected diff: empty. Size: 800 lines since kind start.

### Pre-merge checklist
- [ ] Section tests and `tests/test_sweep_v2_*.py` on the merged candidate against current main
- [ ] `tools/quality_gate.py --checks code` on the candidate
- [ ] Optimization probes on the candidate: 7 exit 0, `o1-lat-storable-walk` exits 1
- [ ] Owner: keep V2-O10 with its compacted guard, or revert it
- [ ] `test_http_base` IPv6 and `test_update_library` tests on a non-root, IPv6 host

Not verified: confidence-review, rewrite-tournament, `/sweep` and the pre-merge mx-architect review are not run by a section controller. Browser and slow tests were not run, and there is no display change. gitleaks is not installed. Timings are from one container.
