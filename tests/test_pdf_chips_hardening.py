import json
from pathlib import Path
from unittest.mock import patch

import pytest

from deploy_workflow import credit_os_chips as chips
from deploy_workflow.derived import Derived, reuse
from deploy_workflow.library_index import REPORT_KIND, Refused
from tests import test_pdf_source_text_and_driver as s1

prep, sources, pub, tbl = s1.launch, s1.sources, s1._published_chips, s1._sources_table
N, sha, write = s1.NAME, s1._sha, s1._write_pdf
PAGE = b'{"page":1,"text":"Revenue"}\n'
BAD_ROW = f"| SRC-02 | {N} | {'0' * 64} |"
CASES = "keys filename-aliases shadowed-filename sources-shadowed-filename same-hash-diff-file"


class TestPdfChipsHardening:
    def _basis(self, name: str) -> chips.Row:
        return chips.Row(1, [f"Basis: {name}, page 1."], [], False)

    def _ambiguous_case(self, sources: Path, case: str) -> tuple[str, str, str, str]:
        same, shadow = case == "same-hash-diff-file", "shadowed" in case
        a, b = ("other.pdf", "annual.pdf") if same or shadow else ("A B.pdf", "A  B.pdf")
        d = {n: sha(write(sources, n, s1.NATIVE if same else n)) for n in (a, b)}
        if case == "keys":
            return tbl(d), a, a, b
        k, k2 = ("SRC-01", "SRC-01") if same else (b if shadow else "SRC-1", "SRC-02")
        t = f"\n{tbl({b: d[b]})}" if "sources-" in case else f"| {k2} | {b} | {d[b]} |\n"
        h = "### Input inventory\n\n| Key | File | sha256 |\n| --- | --- | --- |\n"
        return f"{h}| {k} | {a} | {d[a]} |\n{t}", k if same or shadow else a, a, b

    def test_short_rows_and_permission_error(self, tmp_path: Path) -> None:
        head = ["Role", "Source ID", "File", "sha256"]
        rows = [["Alternate"], ["Alternate", "S1", "", "a"]]
        table = {"type": "table", "headers": head, "rows": [{"cells": row} for row in rows]}
        reg, src = ([{"heading": h, "blocks": [table]}] for h in ("Source register", "Sources"))
        assert list(chips.inventory_tables(reg)) == [(head, rows, 3)]
        assert not chips.inventory(reg) and not chips.inventory_alternates(reg)
        assert list(chips.sources_rows(src)) == [("Alternate", ""), ("Alternate", "a")]
        error = Refused(f"{N} is not a file")
        error.__cause__ = PermissionError(N)
        with patch("deploy_workflow.library_index.read_inside", side_effect=error):
            result = chips._source_text_bytes(tmp_path / "source-text", N)
        assert result == (None, None, "source text unreadable: PermissionError")

    def test_registers_and_nested_pdf_chips(self, sources: Path, prep: s1.Launch) -> None:
        names = ("Annual..2025.pdf", "sub/Annual..2025.pdf")
        d = {n: sha(write(sources, n)) for n in (N, *names)}
        run, s = prep().directory, d.pop(N)
        reg = "### T2 — Source register\n\n| Source ID | File | sha256 |\n| --- | --- | --- |\n"
        reg += f"| SRC-01 | {N} | {s} |\n{BAD_ROW}\n"
        tl = " — |" * 11 + "\n"
        h = "| Source ID | Exact file name | sha256 |" + "".join(f" {n} |" for n in range(11))
        t = f"#### P3 — Input inventory\n\n{h}\n|{' --- |' * 14}\n| `SRC-01` | `{N}` | {s} |{tl}"
        ok = pub(run, f"{t}\n{tbl({N: s})}", N, "SRC-01")
        assert [(c["file"], c["hash_matches_inventory"]) for c in ok] == [(N, True)] * 2
        for md in (reg, t + BAD_ROW + tl):
            (gap,) = pub(run, md, N)
            assert gap["kind"] == "gap" and "different hashes" in gap["reason"]
        got = pub(run, tbl(d), *names)
        assert [(c["file"], c["hash_matches_inventory"]) for c in got] == [(n, True) for n in names]

    @pytest.mark.parametrize("heading", ["### T2 — Source register", "## Sources"])
    def test_two_column_inventory_conflict(self, sources: Path, prep, heading: str) -> None:
        header = f"{heading}\n\n| File | sha256 |\n| --- | --- |\n"
        valid, conflict = (f"| {N} | {h} |\n" for h in (sha(write(sources, N)), "0" * 64))
        variants = (header + valid * 2, header + valid + conflict + valid)
        run = prep().directory
        with reuse(Derived()):
            (ok_pub,), (bad_pub,) = (pub(run, md, N) for md in variants)
        pages = (chips.Pages(run, chips.inventory(s1.sections_of(md))) for md in variants)
        (ok_b,), (bad_b,) = (chips.chips_for_cells(self._basis(N), "CP-1", p) for p in pages)
        for chip in (ok_pub, ok_b):
            assert chip["hash_matches_inventory"] is True and s1.NATIVE in chip["excerpt"]
        for c in (bad_pub, bad_b):
            assert c["reason"] == "two inventory keys hold this file with different hashes"
            assert c["kind"] == "gap"
            assert c["excerpt"] is None and c["hash_matches_inventory"] is None

    def test_backticked_row_alias_and_linked_source_text(self, tmp_path: Path) -> None:
        folder, inv = tmp_path / "source-text", {"SRC-01": (N, s1._sha(PAGE))}
        folder.mkdir()
        (folder / N).write_bytes(PAGE)
        row = chips.Row(1, ["F", "`SRC-01`", "page 1"], ["Finding", "`Source ID`", "Page"], True)
        (before,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
        assert (before["file"], before["excerpt"]) == (N, "Revenue")
        folder.symlink_to(folder.rename(tmp_path / "outside"), target_is_directory=True)
        (gap,) = chips.chips_for_cells(row, "CP-1", chips.Pages(tmp_path, inv))
        assert gap["excerpt"] is None and gap["hash_matches_inventory"] is None

    @pytest.mark.parametrize("seal", [{}, {"workflow_sha256": "0" * 64}])
    def test_completion_seal(self, sources: Path, prep: s1.Launch, seal: dict[str, str]) -> None:
        md = tbl({N: sha(write(sources, N))})
        run, raw = prep().directory, json.dumps({"kind": REPORT_KIND, **seal}).encode()
        with reuse(Derived()):
            for file in ("completed-notes.json", f"completed-{s1._sha(raw)}.json"):
                assert pub(run, md, N)[0]["hash_matches_inventory"] is True
                (run / file).write_bytes(raw)
            (c,) = pub(run, md, N)
        assert (c["hash_matches_inventory"], c["excerpt"], c["quote_found"]) == (False, None, None)
        assert c["reason"]

    @pytest.mark.parametrize("case", CASES.split())
    def test_ambiguous_inventory_key(self, sources: Path, prep: s1.Launch, case: str) -> None:
        md, citation, a, b = self._ambiguous_case(sources, case)
        same, src_sh = case == "same-hash-diff-file", case == "sources-shadowed-filename"
        run, row = prep().directory, chips.Row(1, [citation, "page 1"], ["Source ID", "Page"], True)
        pg = chips.Pages(run, chips.inventory(s1.sections_of(md)))
        rs = (row, *(self._basis(n) for n in ((a, b) if same else (b,) if src_sh else ())))
        for (gap,) in (pub(run, md, citation), *(chips.chips_for_cells(r, "CP-1", pg) for r in rs)):
            assert gap["kind"] == "gap" and gap["reason"] == chips.HASH_CONFLICT
            assert gap["excerpt"] is None and gap["hash_matches_inventory"] is None
        if src_sh:
            (pub_c,), (bc,) = pub(run, md, a), chips.chips_for_cells(self._basis(a), "CP-1", pg)
            for chip in (pub_c, bc):
                assert chip["hash_matches_inventory"] is True and a in chip["excerpt"]

    @pytest.mark.parametrize("changed", ["extract", "workflow", "linked-workflow"])
    def test_unverified_excerpt_reason(self, sources: Path, prep: s1.Launch, changed: str) -> None:
        digest, run = sha(write(sources, N)), prep().directory
        path = run / (f"source-text/{N}" if changed == "extract" else "workflow.json")
        if changed == "linked-workflow":
            path.symlink_to(path.rename(run / "held.json"))
        else:
            path.write_bytes(PAGE if changed == "extract" else b"{}")
        loc = chips.locator("issuer_page", source=N, page=1)
        chip = chips.issuer_chip(loc, 1, "Revenue", chips.Pages(run, {N: (N, digest)}))
        assert chip["hash_matches_inventory"] is False and chip["reason"]
        assert all(chip[k] is None for k in ("excerpt", "quote_found", "match", "match_at"))
