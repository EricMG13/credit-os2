# Brief: Task 3 (PR 4-1b) — method-skill verification (D676) and plugin resolution

Checkout: the worktree you are given; branch as given. Base: `origin/main` `a2f974b923971c94be80009493b5caf36841d349` plus
Task 2's commit (already on your branch: `src/deploy_workflow/iq/__init__.py`, `iq/third_party.py`, the `.importlinter` line).
Plan: `docs/superpowers/plans/2026-12-14-iq-slice-4.md` (PD-1, PD-2, PD-3, PD-5, PD-6; frozen cases LL-1, SV-1).
Spec: `docs/superpowers/specs/2026-12-14-iq.md` rev 9: section 12 (Verify a method skill: Admin only), section 5 (account ids,
server clock, nothing deleted), section 14 row 4.

Standing rules: no stub or fake value standing in for real behaviour; no catch-all hiding a failure (catch only named
exceptions); the answer key (LL-1, SV-1 and the tests below) is not edited and its assertions are not weakened; write the tests
first and see them fail for the stated cause; no new dependency; no `assert` in `src/`; strict mypy, ruff, `ruff format`
clean on changed lines. Commit once (`feat(iq): method-skill verification and plugin resolution (slice 4, Task 3)`) and stop.
Your report ends with `Not verified:`.

## Consumes

- `deploy_workflow.method_scripts`: `ROOT`, `ARCHIVE` (`"docs/reuse/selected-methods/"`), `registered(root) -> dict[str, str]`
  (archive path -> sha256, read from `manifest.json`). Do not import its private `_verified`; do the same check here.
- `deploy_workflow.iq.third_party`: `load`, `ApprovedText`, `RegisterRefused` (Task 2).
- `deploy_workflow.accounts.store.PROFILE_TYPES` (`("reader", "analyst", "admin")`).

## Produces

`src/deploy_workflow/iq/method_skills.py`:

```python
SKILLS: Path        # Path(__file__).with_name("skills"); the folder is NOT created by this task (no skill text yet)

class SkillRefused(ValueError):   # .skill: str; .reason: Literal["skill_refused", "method_refused"]; message names the skill and reason only
class NotAdmin(PermissionError):  # raised by verify/withdraw for a non-admin actor

@dataclass(frozen=True)
class MethodSkill:
    plugin: str; name: str; method: str        # method: an own-method folder name under ARCHIVE + "skills/", e.g. "cp-4-legal-covenant-interpreter"

@dataclass(frozen=True)
class Pair:
    skill: str; method: str                    # the two sha256 hex digests

@dataclass(frozen=True)
class Verification:
    plugin: str; name: str; pair: Pair
    verifier_id: int; at: str; reason: str     # at: server clock, UTC ISO text
    withdrawn_by: int | None = None; withdrawn_at: str | None = None; withdrawn_reason: str | None = None

State = Literal["offered", "not_verified", "changed_since_verified", "method_changed", "skill_refused", "method_refused", "no_text"]

def skill_digest(folder: Path) -> str
    # sha256 of json.dumps(sorted([[rel_posix_path, sha256(bytes)] ...]), separators=(",", ":"), ensure_ascii=True)
    # over every regular file under folder (recursive). A symlink anywhere (file or directory), or a non-regular entry,
    # raises SkillRefused(reason="skill_refused"). A missing folder raises FileNotFoundError (not caught here).
def method_digest(method: str, root: Path = ROOT) -> str
    # the archive paths registered under ARCHIVE + f"skills/{method}/"; each file's bytes must hash to its registered
    # sha256 and every regular file on disk under that folder must be registered, else SkillRefused(reason="method_refused");
    # no registered path for the method -> method_refused. Digest: same canonical form over [archive_path, sha256] pairs.
    # `method` must be a single folder name (no "/", no "..", not empty) else method_refused.
def current_pair(skill: MethodSkill, *, skills: Path = SKILLS, root: Path = ROOT) -> Pair   # skills/<plugin>/<name>/
def verify(skill: MethodSkill, pair: Pair, *, actor_id: int, actor_profile: str, reason: str, now: datetime) -> Verification
    # NotAdmin unless actor_profile == "admin"; ValueError if reason.strip() is empty; at = now in UTC ISO text.
def withdraw(v: Verification, *, actor_id: int, actor_profile: str, reason: str, now: datetime) -> Verification
    # NotAdmin unless admin; ValueError for an empty reason or an already withdrawn verification; returns a copy with the three fields set.
def skill_state(skill: MethodSkill, verifications: Sequence[Verification], *, skills: Path = SKILLS, root: Path = ROOT) -> State
    # no folder skills/<plugin>/<name> -> "no_text"; SkillRefused -> its reason; the latest verification for (plugin, name)
    # by `at` (ties: the later one in the sequence) that is not withdrawn: none -> "not_verified"; its pair.skill differs ->
    # "changed_since_verified"; else its pair.method differs -> "method_changed"; else "offered".
    # Only SkillRefused is caught; any other error propagates.
```

`src/deploy_workflow/iq/plugins.py`:

```python
@dataclass(frozen=True)
class Plugin:
    id: str; title: str; skills: tuple[MethodSkill, ...]; texts: tuple[str, ...]   # texts: third-party register ids

LEVERAGED_LOANS = Plugin("leveraged-loans", "Leveraged Loans", skills=(
    MethodSkill("leveraged-loans", "covenants", "cp-4-legal-covenant-interpreter"),
    MethodSkill("leveraged-loans", "refinancing", "cp-3c-refinancing-lme-risk"),
    MethodSkill("leveraged-loans", "liquidity", "cp-2d-liquidity-cash-flow-bridge"),
    MethodSkill("leveraged-loans", "downside", "cp-2a-downside-pathway"),
    MethodSkill("leveraged-loans", "recovery", "cp-4c-restructuring-fulcrum"),
    MethodSkill("leveraged-loans", "relative-value", "cp-3-relative-value-security-selection"),
), texts=())   # the skill list is a proposal awaiting the owner (plan O-4); say so in a comment
SOVEREIGN = Plugin("sovereign", "Sovereign", skills=(), texts=())   # no own method exists (plan O-2)
PLUGINS: tuple[Plugin, ...] = (LEVERAGED_LOANS, SOVEREIGN)

TextState = Literal["offered", "text_not_registered", "register_refused"]

@dataclass(frozen=True)
class Resolved:
    plugin: Plugin
    skills: tuple[tuple[MethodSkill, State], ...]       # in plugin order
    texts: tuple[tuple[str, TextState], ...]            # in plugin order
    available: bool
    reasons: tuple[str, ...]   # when unavailable: "no_content" alone if the plugin names nothing, else every distinct
                               # withheld code in first-seen order (skills first, then texts); empty when available

def resolve(plugin: Plugin, verifications: Sequence[Verification], *, skills: Path = SKILLS, root: Path = ROOT,
            texts_folder: Path = third_party.FOLDER) -> Resolved
    # texts: load(texts_folder) once only if plugin.texts is non-empty; RegisterRefused -> every text "register_refused";
    # an id not among the loaded ids -> "text_not_registered". available = any skill "offered" or any text "offered".
    # resolve writes nothing.
```

Also add one invariant test that every `MethodSkill.method` named in `PLUGINS` is a folder under the real
`docs/reuse/selected-methods/skills/` and that `method_digest` succeeds for it on the real archive (so a typo in a method
name fails a test, not a run).

## Tests — the answer key; names fixed

`tests/test_iq_method_skills.py` (synthetic skill folders and a synthetic archive under `tmp_path`: write
`docs/reuse/selected-methods/manifest.json` with `{"files": [{"archive_path": ..., "sha256": ...}, ...]}` and the files; our
own words only):
- `test_skill_digest_is_order_and_path_bound` — same files written in a different order: same digest; one file renamed: different.
- `test_skill_digest_refuses_symlinks` — a symlinked file; a symlinked subfolder: `skill_refused`.
- `test_method_digest_refuses_unregistered_or_changed_bytes` — an extra unregistered file on disk; one byte changed in a
  registered file; a method with no registered file; method names `""`, `"a/b"`, `".."`: each `method_refused`.
- `test_real_archive_methods_digest` — `method_digest("cp-4-legal-covenant-interpreter")` on the real repository returns a
  64-hex string and equals itself on a second call.
- `test_only_an_admin_verifies_or_withdraws` — `"analyst"` and `"reader"` raise `NotAdmin` for both; `"admin"` succeeds;
  an empty or whitespace reason raises `ValueError`; withdrawing twice raises `ValueError`.
- `test_ll1_states` (frozen case LL-1, fixtures): verified at the current pair -> `offered`; one byte changed in the skill ->
  `changed_since_verified`; the method's registered file and its manifest sha256 both changed to new bytes -> `method_changed`;
  only the file changed (manifest not) -> `method_refused`; the verification withdrawn -> `not_verified`; a later verification
  at the new pair after a change -> `offered` again; a symlink in the skill folder -> `skill_refused`; no skill folder -> `no_text`.
- `test_latest_verification_wins` — two verifications for one skill, the older at the current pair and the newer at an old pair:
  `changed_since_verified`; reversed: `offered`.

`tests/test_iq_plugins.py`:
- `test_ll1_shipped_leveraged_loans_is_unavailable_no_text` — `resolve(LEVERAGED_LOANS, [])` on the real tree: six skills each
  `no_text`, no texts, `available` False, `reasons == ("no_text",)`.
- `test_sv1_sovereign_has_no_content` — `resolve(SOVEREIGN, [])`: no skills, no texts, `available` False,
  `reasons == ("no_content",)`.
- `test_ll1_offered_with_fixtures` — a fixture plugin with two skills (one verified at its current pair, one not) and a
  fixture archive: available True, states `offered` and `not_verified`, `reasons == ()`.
- `test_ll1_text_not_registered_and_register_refused` — a plugin naming text id `t1` with an empty register:
  `text_not_registered`; with a register refused (licence `NOASSERTION`): `register_refused`; with a valid fixture entry `t1`
  (Task 2's shape): `offered` and available True.
- `test_every_named_method_exists_in_the_archive` — the invariant above, over `PLUGINS`.
- `test_resolve_writes_nothing` — mtimes and names under the fixture tree unchanged.

## Commands (run here; report each with exit code)

```
timeout 300 uv run pytest tests/test_iq_method_skills.py tests/test_iq_plugins.py tests/test_iq_third_party.py -q
timeout 300 uv run lint-imports
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```
Paste the red step (tests run before the modules exist). Report `git diff --stat` for your commit and end with `Not verified:`.
