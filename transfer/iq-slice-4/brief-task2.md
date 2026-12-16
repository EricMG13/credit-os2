# Brief: Task 2 (PR 4-1a) — third-party text register, loader and notice

Checkout `/home/user/credit-os2`, branch `claude/exciting-volta-v5znon`. Base for the diff: `origin/main` `a2f974b923971c94be80009493b5caf36841d349`.
Plan: `docs/superpowers/plans/2026-12-14-iq-slice-4.md` (PD-4, frozen cases T-1 to T-8). Spec: `docs/superpowers/specs/2026-12-14-iq.md` rev 9, section 14 row 4.

Standing rules: no stub or fake value standing in for real behaviour; no catch-all hiding a failure (catch only named
exceptions, never bare `except`/`except Exception`); the answer key (T-1 to T-8 below, copied from the plan) is not edited
and its assertions are not weakened; a test is written first and seen to fail for the stated cause; no new dependency; no
`assert` in `src/`; strict mypy, ruff and `ruff format` clean on changed lines. Your report ends with a `Not verified:` line.
Do not commit to any branch other than the one you are on; commit your work as one commit (message
`feat(iq): third-party text register, loader and notice (slice 4, Task 2)`), then stop.

## Files

New:
- `src/deploy_workflow/iq/__init__.py` — one docstring line: `"""IQ: analysts' views and the research chat (docs/superpowers/specs/2026-12-14-iq.md)."""`
- `src/deploy_workflow/iq/third_party.py`
- `src/deploy_workflow/iq/third_party/register.json` — exactly `{"entries": []}` plus a trailing newline. NOTE: a package
  module `third_party.py` and a data folder `third_party/` with the same stem conflict for Python imports. So name the data
  folder `src/deploy_workflow/iq/third_party_texts/` (holding `register.json` and, later, approved files) and record that in
  your report; the plan's path is corrected by the coordinator.
- `tests/test_iq_third_party.py`

Edited (one line):
- `.importlinter`: add ` : iq` to the end of the first `layers =` line of `[importlinter:contract:deploy-workflow-layers]`
  (the line that starts `run_start : inbox : signal : ... : accounts : ...`). Nothing else.

Check the package data is included when the project is built: read `pyproject.toml` (`[tool.setuptools]`/`package-data` or
the build backend's include rules) and, if JSON under `src/deploy_workflow/` is not included already, report it (do not change
packaging in this task; say what you found).

## Produces (`iq/third_party.py`)

```python
APPROVED_LICENCES: tuple[str, ...] = ("Apache-2.0",)   # widened only by an owner ruling
FOLDER: Path   # Path(__file__).with_name("third_party_texts")
REGISTER = "register.json"
Reason = Literal["licence", "approval", "hash", "notice_hash", "path", "unregistered", "duplicate", "shape"]

class RegisterRefused(ValueError):
    """The whole register is refused. .entry: the entry id (or the file name for `unregistered`, or None for `shape`);
    .reason: Reason. The message names the entry and the reason only, never any text or notice bytes."""

@dataclass(frozen=True)
class ApprovedText:
    id: str; file: str; sha256: str; licence: str; origin: str; upstream_revision: str
    notice_file: str; notice_sha256: str; changes: str; approved_by: str; approved_on: str
    text: str          # the file's bytes decoded as UTF-8 (strict)
    notice: str        # the notice file's bytes decoded as UTF-8 (strict)

def load(folder: Path = FOLDER) -> tuple[ApprovedText, ...]:
    """Every entry of `folder/register.json`, in register order, or RegisterRefused."""

def notice_text(texts: Sequence[ApprovedText]) -> str:
    """For each text, in order: its notice, then lines `Origin: <origin>`, `Revision: <upstream_revision>`,
    `Licence: <licence>`, `Changes: <changes>`; blocks separated by one blank line. Empty string for no texts."""
```

Rules for `load` (each refusal raises `RegisterRefused` naming the entry; check in this order per entry, entries in order,
then the folder-level `unregistered` check last):
1. `shape`: the register is not a JSON object with an `entries` list; an entry is not an object whose eleven fields
   (`id`, `file`, `sha256`, `licence`, `origin`, `upstream_revision`, `notice_file`, `notice_sha256`, `changes`,
   `approved_by`, `approved_on`) are all strings; an unknown extra field; bytes not UTF-8. (An `approved_by`/`approved_on`
   that is present but empty or only whitespace is `approval`, not `shape`.)
2. `duplicate`: an id already seen, or a `file`/`notice_file` already used by an earlier entry (as file or notice).
3. `licence`: `licence` not in `APPROVED_LICENCES` (exact match).
4. `approval`: `approved_by` or `approved_on` empty or whitespace.
5. `path`: `file` or `notice_file` is absolute, contains a `..` part, contains a backslash, is empty, names `register.json`,
   resolves (strict) outside `folder`, is a symlink or any component of it is a symlink, or is not a regular file.
6. `hash`: sha256 of the text file's bytes is not `sha256` (lowercase hex compare); `notice_hash`: same for the notice.
7. `unregistered`: after all entries pass, any regular file or symlink anywhere under `folder` (recursive) other than
   `register.json` and the files and notices named by entries. `.entry` is the relative path.
Read each file once (bytes), hash those bytes, decode those same bytes. A file that cannot be read (`OSError`) is not caught:
it propagates. `load` writes nothing.

## Tests (`tests/test_iq_third_party.py`) — the answer key; names fixed

Fixtures write synthetic files into `tmp_path` (our own words, e.g. "Synthetic method text for tests." and a synthetic notice
"Synthetic notice for tests."). No real third-party text. Use a helper that writes a valid one-entry register (licence
`Apache-2.0`, `approved_by` `D-test`, `approved_on` `2026-12-16`) and lets a test change one field.

- `test_t1_shipped_register_is_empty` — `load()` on the shipped folder returns `()`, and `notice_text(())` is `""`.
- `test_t2_approved_entry_loads_with_its_notice` — the fixture loads one `ApprovedText` whose `text` and `notice` equal the
  file contents; `notice_text` holds the notice, `Origin: `, `Revision: `, `Licence: Apache-2.0`, `Changes: ` with the values.
- `test_t3_unapproved_licence_is_refused` — `NOASSERTION`, and also `apache-2.0` (case differs), and `""`: reason `licence`.
- `test_t4_missing_approval_is_refused` — `approved_by` `""`, `"  "`; `approved_on` `""`: reason `approval`.
- `test_t5_changed_bytes_are_refused` — one byte of the text changed: `hash`; one byte of the notice changed: `notice_hash`.
- `test_t6_paths_outside_the_folder_are_refused` — `file` `../x.md` (with that file existing outside), an absolute path,
  a symlink inside the folder pointing to a file inside the folder, a file inside a symlinked subfolder, `register.json`:
  each reason `path`.
- `test_t7_unregistered_file_is_refused` — an extra file `stray.md` in the folder (and one in a subfolder): `unregistered`,
  `.entry` the relative path.
- `test_t8_duplicate_id_or_file_is_refused` — two entries with one id; two entries with one file; an entry whose notice is
  another's file: `duplicate`.
- `test_refusal_message_never_holds_the_text` — for each refusal above built with a text containing the marker
  `SECRET-MARKER-7`, `str(exc)` and `repr(exc)` do not contain it.
- `test_shape_refusals` — not an object; `entries` not a list; a missing field; a non-string field; an extra field; a register
  that is not UTF-8: reason `shape`.
- `test_load_writes_nothing` — the folder's file names, sizes and mtimes are unchanged after a successful and a refused load.

## Commands (run here; report each with its exit code)

```
timeout 300 uv run pytest tests/test_iq_third_party.py -q
timeout 300 uv run lint-imports
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```
First run the tests before `third_party.py` exists and paste the failure (ImportError/ModuleNotFoundError) as the red step.

## Return

Report: files changed with line counts (`git diff --stat origin/main...HEAD` after commit), the red step output (short), each
command with exit code, the packaging finding, and anything you could not do. End with `Not verified:`.
