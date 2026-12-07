// D216 (owner, D-WRP2-107): a closing Bloomberg code leaves every drawn name; Evidence and the
// trace keep the written cell.
import { expect, it } from "vitest";
import {
  drawnEntry,
  withoutInstrumentCode,
  withoutProseInstrumentCodes,
  writtenEntry,
} from "./drawnNames";
import type { OutputEntry } from "./publishedReport";
import { entry, section, table } from "./report/overview/rows.fixture";

it.each([
  ["Synthetic peer B1 / BL4793859", "Synthetic peer B1"],
  ["Synthetic loan index / I38940US", "Synthetic loan index"],
  ["Synthetic loan index / I38940US Index", "Synthetic loan index"],
  ["Synthetic peer K / BL522943 Corp", "Synthetic peer K"],
  ["Synthetic label; Tranche J, BL466719 Corp", "Synthetic label; Tranche J"],
  [
    "Synthetic tranche J; provisional sheet BL466719 Corp",
    "Synthetic tranche J; provisional sheet",
  ],
  ["**Synthetic peer B1 / BL4793859**", "**Synthetic peer B1**"],
  ["1L TL B 2031 SOFR+250 / BL4793859", "1L TL B 2031 SOFR+250"],
  ["Synthetic Class I / II notes", "Synthetic Class I / II notes"],
  ["Synthetic BL2 holdings", "Synthetic BL2 holdings"],
  ["1,871", "1,871"],
  // A name that is only a code, or opens with one, or lists codes, stays as written.
  ["BL466719 Corp", "BL466719 Corp"],
  ["BL466719 Corp / J", "BL466719 Corp / J"],
  ["BL466719 Corp, BL522943 Corp", "BL466719 Corp, BL522943 Corp"],
])("draws %j as %j", (written, drawn) => {
  expect(withoutInstrumentCode(written)).toBe(drawn);
});

it.each([
  ["BL466719 Corp, BL522943 Corp", "BL466719 Corp, BL522943 Corp"],
  ["The sheet BL466719 Corp, BL522943 Corp.", "The sheet BL466719 Corp, BL522943 Corp."],
  ["The provisional sheet BL466719 Corp.", "The provisional sheet."],
])("draws prose %j as %j", (written, drawn) => {
  expect(withoutProseInstrumentCodes(written)).toBe(drawn);
});

const handoff = (rows: string[][]): OutputEntry =>
  entry("CP-3", [], [section("Peers", 10, table(11, ["Comparator", "Size"], rows))]);
const names = (output: OutputEntry) =>
  output.sections.flatMap(({ blocks }) =>
    blocks.flatMap((block) =>
      block.type === "table" ? block.rows.map((row) => row.cells[0]) : [],
    ),
  );

it("keeps the written handoff behind the drawn one", () => {
  const written = handoff([["Peer A / BL1111111", "1,871"]]);
  const drawn = drawnEntry(written);
  expect(names(drawn)).toEqual(["Peer A"]);
  expect(names(writtenEntry(drawn))).toEqual(["Peer A / BL1111111"]);
  // A copy of the drawn entry still finds it, and drawing twice changes nothing.
  expect(writtenEntry({ ...drawn })).toBe(written);
  expect(drawnEntry(drawn)).toBe(drawn);
});

it("returns a handoff with no closing code as it is", () => {
  const written = handoff([["Peer A", "1,871"]]);
  expect(drawnEntry(written)).toBe(written);
});

it("tells apart two names that differ only by their code", () => {
  const drawn = drawnEntry(
    handoff([
      ["Peer A / BL1111111", "1"],
      ["Peer A / BL2222222", "2"],
      ["Peer A / BL1111111 Corp", "3"],
    ]),
  );
  expect(names(drawn)).toEqual(["Peer A", "Peer A · 2", "Peer A"]);
});

const cells = (output: OutputEntry) =>
  output.sections.flatMap(({ blocks }) =>
    blocks.flatMap((block) => (block.type === "table" ? block.rows.map((row) => row.cells) : [])),
  );

it("draws one written name one way across the handoff, so joins by name keep their row", () => {
  const drawn = drawnEntry(
    entry(
      "CP-3",
      [],
      [
        section("Peers", 10, table(11, ["Comparator"], [["Loan B / BL1111111"]])),
        section("Data", 20, table(21, ["Instrument"], [["Loan B"], ["Loan B / BL1111111"]])),
      ],
    ),
  );
  expect(cells(drawn)).toEqual([["Loan B · 2"], ["Loan B"], ["Loan B · 2"]]);
});

it("never draws a coded name as a name the handoff writes or draws elsewhere", () => {
  const drawn = drawnEntry(
    handoff([
      ["Peer A / BL1111111", "Peer A · 2"],
      ["Peer A / BL2222222", "Peer A"],
      ["Peer A · 2 / BL3333333", "–"],
    ]),
  );
  expect(cells(drawn)).toEqual([
    ["Peer A · 3", "Peer A · 2"],
    ["Peer A · 4", "Peer A"],
    ["Peer A · 2 · 2", "–"],
  ]);
});

it("tells a coded name apart from the same name written without one in its column", () => {
  const drawn = drawnEntry(
    handoff([
      ["Peer A", "1"],
      ["Peer A / BL2222222", "2"],
    ]),
  );
  expect(names(drawn)).toEqual(["Peer A", "Peer A · 2"]);
});
