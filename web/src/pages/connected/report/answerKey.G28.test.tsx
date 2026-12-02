// Answer key S3-T4a, ruling G-28 (Financial foundation, Earnings changes, Forward model).
// Northbridge holds FY2023 and FY2024 only. Visible text and roles only; the implementer does not
// edit this file.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

const PAGES = [
  ["Financial foundation", "CP-1"],
  ["Earnings changes", "CP-1B"],
  ["Forward model", "CP-2G"],
] as const;

const CHIP_ROLES = ["button", "radio", "tab", "checkbox", "option"] as const;

// Earnings changes draws its chips through S2's earningsDelta.tsx, which S3 wires after L-S2b
// lands (C-S3-6). Until then those cases are expected to fail; turn them back into it() at the
// re-merge. L-S2b
const waitsForS2 = (id: string) => (id === "CP-1B" ? it.fails : it);

const chips = (name: string | RegExp) =>
  CHIP_ROLES.flatMap((role) => screen.queryAllByRole(role, { name }));

describe.each(PAGES)("G-28 %s", (title, id) => {
  const page = () => renderModulePage(id, title, northbridge(id));

  waitsForS2(id)("G-28 one period chip FY, selected", () => {
    // L-S2b
    page();
    const fy = chips("FY");
    expect(fy).toHaveLength(1);
    const chip = fy[0] as HTMLElement;
    const selected = ["aria-pressed", "aria-checked", "aria-selected"].some(
      (attribute) => chip.getAttribute(attribute) === "true",
    );
    expect(selected).toBe(true);
  });

  it("G-28 no LTM or Quarter chip", () => {
    page();
    expect(chips(/^(LTM|Quarter)$/)).toHaveLength(0);
  });

  it("G-28 no separate YoY/QoQ control", () => {
    page();
    expect(chips(/^(YoY|QoQ)$/)).toHaveLength(0);
  });

  waitsForS2(id)("G-28 no module count beside the chips", () => {
    // L-S2b
    page();
    const [chip] = chips("FY");
    expect(chip, "the FY chip").toBeDefined();
    const group =
      chip?.closest('[role="group"],[role="tablist"],[role="radiogroup"],[role="toolbar"]') ??
      chip?.parentElement ??
      null;
    expect(textOf(group)).not.toMatch(/\d/);
  });
});

describe.each([
  ["Financial foundation", "CP-1"],
  ["Earnings changes", "CP-1B"],
] as const)("G-28 change badges on %s", (title, id) => {
  it("G-28 change badges read YoY", () => {
    renderModulePage(id, title, northbridge(id));
    // A change badge names its comparator after the change ("+0.80x YoY"); C-S3-6 removed the
    // free-standing caption, so the key matches the badge text, not a lone "YoY" element.
    expect(screen.getAllByText(/\sYoY$/).length).toBeGreaterThan(0);
  });
});
