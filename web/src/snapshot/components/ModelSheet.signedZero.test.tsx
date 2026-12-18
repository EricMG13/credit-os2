// A written money figure that rounds to zero at one place is drawn without a sign: "-0.04" is "0.0".
// Expected text is worked by hand from the written figure, never read back from the sheet.
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it } from "vitest";
import { SnapshotApp } from "../SnapshotApp";
import type { ModelRow } from "../types";
import { makePayload } from "./payload.fixture";

beforeEach(() => {
  window.location.hash = "#model";
});
afterEach(() => {
  cleanup();
  window.location.hash = "";
});

function drawn(written: string): string {
  const payload = makePayload();
  const row: ModelRow = {
    id: "r-fx",
    label: "Other items",
    display: "Other items",
    style: "plain",
    groupParentId: null,
    editable: true,
    formatKind: "money",
    unit: null,
    cells: { ltm: { value: written, display: written, traceId: "t.profile", reason: null } },
  };
  payload.model.sections = [{ id: "is", title: "Income statement", rows: [row] }];
  render(<SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />);
  const cell = document.querySelector<HTMLElement>('[data-cell="r-fx:ltm"]');
  if (cell === null) throw new Error("The written cell is not drawn");
  return cell.textContent.trim();
}

it.each([
  ["-0.04", "0.0"],
  ["0.04", "0.0"],
  ["-0.06", "-0.1"],
  ["-12.345", "-12.3"],
])("draws the written money figure %s as %s", (written, expected) => {
  expect(drawn(written)).toBe(expected);
});
