import { describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { overallReadiness } from "./sourceReadinessData";

const gate = (boundary: string) =>
  entry(
    "CP-0",
    [],
    [
      section(
        "T1 Input gate",
        7,
        table(
          9,
          ["Gate field", "Resolved input", "Readiness boundary", "Source"],
          [["Objective and profile", "Objective", boundary, "S1"]],
        ),
      ),
    ],
  );

describe("overall readiness state followed by punctuation", () => {
  it.each([
    ["READY.", "Ready", ""],
    ["BLOCKED, pending prior deliverable", "Blocked", "pending prior deliverable"],
    ["READY; limits apply", "Ready", "limits apply"],
    ["CONDITIONAL; x", "Conditional", "x"],
  ])("reads %s", (cell, word, context) => {
    const result = overallReadiness(gate(cell));
    expect(result?.word).toBe(word);
    expect(result?.context).toBe(context);
  });
  it.each(["READYING", "BLOCKEDX"])("leaves %s unread", (cell) => {
    expect(overallReadiness(gate(cell))).toBeNull();
  });
});
