import path from "node:path";
// Synthetic, built from the module contract (src/deploy_vii/cp5_integrity.py registers and
// methods/cp5.md); not a real handoff. No real CP-5 handoff is retained. The empty/thin case uses
// the retained synthetic CP-5 fixture. Every expected value below is written out by hand.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, Section } from "../../publishedReport";
import { entry as buildEntry, table } from "../overview/rows.fixture";
import { cp5Entry } from "./fixtures/load";
import { fixtureEntry } from "./markdown.fixture";
import { ClearanceLead } from "./validation";
import { renderValidationSlots } from "./validation.fixture";
import { clearance, gapRegister, issues, moduleIntegrity, withoutCounts } from "./validationData";

afterEach(cleanup);

let at = 0;
const tbl = (heading: string, headers: string[], ...rows: string[][]): Section => ({
  heading,
  level: 3,
  line: (at += 20),
  blocks: [table((at += 2), headers, rows)],
});
const text = (heading: string, paragraph: string): Section => ({
  heading,
  level: 3,
  line: (at += 20),
  blocks: [{ type: "text", line: (at += 2), end: at, text: paragraph }],
});
const FINDINGS: Section = { heading: "Findings", level: 2, line: 1, blocks: [] };
/** What the Clearance tile draws in its figure view (the table view holds the same rows, hidden). */
const figureText = () =>
  screen.getByRole("region", { name: "Clearance" }).querySelector('[data-view="figure"]')
    ?.textContent ?? "";

const cp5 = (...sections: Section[]): OutputEntry =>
  buildEntry("CP-5", [], [FINDINGS, ...sections]);

const VERDICT = tbl(
  "T5B.8 Integrity verdict",
  ["Item", "Value"],
  ["Status", "Restricted over the evaluated set"],
  ["Evaluated set", "CP-1, CP-2"],
  ["Not evaluated", "CP-3"],
  ["Scope", "Describes the evaluated set only: a module outside it is not implied to pass"],
);
const GAPS = tbl(
  "T5B.5 Integrity gaps",
  ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
  [
    "CP-5-GAP-001",
    "Debt schedule missing",
    "Maturities unknown",
    "CP-1, CP-2D",
    "Critical",
    "Obtain the signed debt schedule",
  ],
  ["CP-5-GAP-002", "Cover ratio dated", "Stale", "CP-2", "Minor", "Re-check the cover ratio"],
  [
    "CP-5-GAP-003",
    "Owner unknown",
    "Cannot assign",
    "Report level",
    "Material",
    "Not supplied: owner not named",
  ],
);
const CONTRADICTIONS = tbl(
  "T5B.3 Cross-module contradictions",
  ["Contradiction", "Claims", "Nature", "Severity", "Rationale"],
  ["Leverage differs", "A vs B", "Numeric", "Material", "Two modules state different leverage"],
  ["Cash differs", "C vs D", "Numeric", "Critical", "Cash is stated twice"],
);
const INTEGRITY = tbl(
  "T5B.6 Module integrity status",
  ["Module", "Head status", "CP-5 findings", "Result"],
  ["CP-1", "accepted", "None", "Evaluated: no finding"],
  ["CP-2", "restricted", "CP-5-GAP-002", "Evaluated with findings"],
  ["CP-3", "blocked (up the input chain)", "None", "Blocked upstream: not evaluated"],
  ["CP-4", "accepted", "None", "Something unexpected"],
);
const full = () => cp5(VERDICT, GAPS, CONTRADICTIONS, INTEGRITY);

describe("clearance", () => {
  it("reads the status word from the verdict row and shows the scope apart", () => {
    expect(clearance(full())).toMatchObject({
      status: "Restricted",
      scope: "over the evaluated set",
      notEvaluated: { text: "Security selection" },
      shape: "half",
      source: "verdict",
    });
  });
  it("shapes Accepted as filled and an unknown word as a neutral ring", () => {
    const word = (status: string) =>
      clearance(cp5(tbl("V", ["Item", "Value"], ["Status", status])))?.shape;
    expect(word("Accepted over the evaluated set")).toBe("filled");
    expect(word("Cleared over the evaluated set")).toBe("filled");
    expect(word("Blocked over the evaluated set")).toBe("slash");
    expect(word("Pending review")).toBe("ring");
  });
  it("falls back to the bottom line's first paragraph, whole, then to nothing", () => {
    const one = cp5(text("Bottom line", "Evidence is thin."));
    expect(clearance(one)).toMatchObject({
      status: "Evidence is thin.",
      shape: null,
      source: "bottom line",
    });
    const two = cp5(
      text(
        "Bottom line",
        "Cleared for the U.S. notes only. Committee use is restricted to the evaluated set.",
      ),
    );
    expect(clearance(two)?.status).toBe(
      "Cleared for the U.S. notes only. Committee use is restricted to the evaluated set.",
    );
    expect(clearance(cp5())).toBeNull();
  });
  it("does not guess when two tables both carry a Status row", () => {
    const two = cp5(VERDICT, tbl("Other", ["Item", "Value"], ["Status", "Accepted"]));
    expect(clearance(two)).toBeNull();
  });
  it("treats a stated gap in the Status row as no verdict", () => {
    const gap = cp5(tbl("V", ["Item", "Value"], ["Status", "Not supplied: not assessed"]));
    expect(clearance(gap)).toBeNull();
  });
});

describe("the clearance decision's count clauses", () => {
  const limit = (rest: string) =>
    clearance(cp5(text("Clearance decision", "CLEARANCE DECISION: Fail. " + rest)))?.limit?.text;
  it("cuts count clauses by span and keeps every other character as written", () => {
    expect(limit("Cover is 3.1x. Critical Issues: 1.")).toBe("Cover is 3.1x.");
    expect(limit("U.S. holders excluded. Minor Issues: 2.")).toBe("U.S. holders excluded.");
    expect(limit("Cover is 3.1x.\nCritical Issues: 1.\nCommittee Use: Blocked.")).toBe(
      "Cover is 3.1x. Committee Use: Blocked.",
    );
    expect(limit("Material Issues: 1 (covenant). Committee Use: Blocked.")).toBe(
      "Committee Use: Blocked.",
    );
    expect(limit("Critical Issues: one. Committee Use: Blocked.")).toBe("Committee Use: Blocked.");
    expect(limit("Critical Issues: 1; Material Issues: 1. Committee Use: Blocked.")).toBe(
      "Committee Use: Blocked.",
    );
  });
  it("keeps clauses that are not severity counts", () => {
    expect(limit("Critical path: 3.")).toBe("Critical path: 3.");
    expect(limit("Minor amendments were made.")).toBe("Minor amendments were made.");
    expect(limit("Cover is 3.1x. Held for the U.S. notes; review again.")).toBe(
      "Cover is 3.1x. Held for the U.S. notes; review again.",
    );
  });
  it("draws no limit when only counts follow the status", () => {
    expect(
      clearance(
        cp5(
          text(
            "Clearance decision",
            "CLEARANCE DECISION: Fail. Critical Issues: 1. Material Issues: 1.",
          ),
        ),
      )?.limit,
    ).toBeNull();
    expect(clearance(cp5(text("Clearance decision", REAL_CLEARANCE)))?.limit?.text).toBe(
      "Committee Use: Blocked.",
    );
  });
  it("does not end a count clause at a decimal point", () => {
    for (const s of [
      "Minor: 2.5x covenant headroom. Committee Use: Blocked.",
      "Cover is 3.1x. Material: 3.2% of revenue at risk.",
      "Critical Issues: 1.5x cover.",
    ]) {
      expect(withoutCounts(s)).toBe(s);
    }
    expect(limit("Minor: 2.5x covenant headroom. Committee Use: Blocked.")).toBe(
      "Minor: 2.5x covenant headroom. Committee Use: Blocked.",
    );
    expect(limit("Critical Issues: 1. Minor: 2.5x covenant headroom.")).toBe(
      "Minor: 2.5x covenant headroom.",
    );
  });
  it("cuts comma-joined and bracketed count clauses whole (S3-L3c-1)", () => {
    expect(withoutCounts("Critical Issues: 1, Material Issues: 2.")).toBe("");
    expect(withoutCounts("Critical Issues: 1, Material Issues: 2. Committee Use: Blocked.")).toBe(
      "Committee Use: Blocked.",
    );
    expect(withoutCounts("(Critical Issues: 1 (blocking))")).toBe("");
    expect(withoutCounts("(Critical Issues: 1 (blocking)). Committee Use: Blocked.")).toBe(
      "Committee Use: Blocked.",
    );
    expect(withoutCounts("Cover 3.1x; (Material Issues: 2 (cover 3.1x)); review.")).toBe(
      "Cover 3.1x; review.",
    );
  });
  it("keeps a count followed by a digit-led sentence whole rather than guess a decimal (S3-L3c-1)", () => {
    const s = "Critical Issues: 1.2025 review.";
    expect(withoutCounts(s)).toBe(s);
    expect(withoutCounts("Critical Issues: 1. 2025 review.")).toBe("2025 review.");
  });
  it("keeps a bracketed count that runs on into a sentence whole (S3-L3c-1)", () => {
    for (const s of [
      "(Material: 2) remain open in the covenant test.",
      "(Material Issues: 2), of which one is the leverage covenant at 6.5x.",
      "(Critical: 1).5x cover.",
    ]) {
      expect(withoutCounts(s)).toBe(s);
    }
  });
  it("removes no digit outside a count clause (S3-L3c-1)", () => {
    const rest = "Cover 3.1x, 2025 notes (4 of 5); Committee Use: Blocked.";
    for (const s of [
      `Critical Issues: 1, Material Issues: 2. ${rest}`,
      `(Critical Issues: 1 (blocking)) ${rest}`,
      `${rest} Critical Issues: 1.`,
    ]) {
      const kept = withoutCounts(s);
      const digits = (t: string) => t.replace(/\D/g, "");
      expect(digits(kept)).toBe(digits(rest));
    }
  });
  it("withoutCounts rewrites nothing but the count clauses", () => {
    expect(withoutCounts("Cover is 3.1x.\nCritical Issues: 1.\nCommittee Use: Blocked.")).toBe(
      "Cover is 3.1x.\nCommittee Use: Blocked.",
    );
    const s = "Cover is 3.1x.  Held for the U.S. notes;\nreview again.";
    expect(withoutCounts(s)).toBe(s);
    expect(
      withoutCounts("Critical Issues: 1 (cover 3.1x, U.S. notes). Committee Use: Blocked."),
    ).toBe("Committee Use: Blocked.");
    const held = "Critical Issues: 1 for U.S. holders. Committee Use: Blocked.";
    expect(withoutCounts(held)).toBe(held);
    expect(withoutCounts("Cover thin; Critical Issues: 1.")).toBe("Cover thin;");
  });
});

function remediation(entry: OutputEntry) {
  const { gaps } = gapRegister(entry);
  return gaps.state === "rows" ? gaps.issues : null;
}

describe("issues", () => {
  it("counts the rows of both registers by severity word, in the handoff's order", () => {
    const found = issues(full());
    expect(found.total).toBe(5);
    expect(
      found.groups.map((group) => [
        group.severity.word,
        group.issues.filter((issue) => issue.kind === "gap").length,
        group.issues.filter((issue) => issue.kind === "contradiction").length,
      ]),
    ).toEqual([
      ["Critical", 1, 1],
      ["Minor", 1, 0],
      ["Material", 1, 1],
    ]);
  });
  it("keeps any other severity word as written, unranked, in the handoff's order", () => {
    const odd = cp5(
      tbl(
        "G",
        ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
        ["g1", "a", "b", "CP-1", "High", "Fix"],
        ["g2", "a", "b", "CP-1", "Not supplied: not rated", "Fix"],
        ["g3", "a", "b", "CP-1", "Minor", "Fix"],
        ["g4", "a", "b", "CP-1", "Critical (blocks committee)", "Fix"],
        ["g5", "a", "b", "CP-1", "Critical", "Fix"],
        ["g6", "a", "b", "CP-1", "minor", "Fix"],
      ),
    );
    expect(
      issues(odd).groups.map((group) => [
        group.severity.word,
        group.severity.known,
        group.issues.length,
      ]),
    ).toEqual([
      ["High", false, 1],
      ["Severity not stated", false, 1],
      ["Minor", true, 1],
      ["Critical (blocks committee)", false, 1],
      ["Critical", true, 1],
      ["minor", false, 1],
    ]);
  });
  it("does not count a register row of None in every cell as an issue", () => {
    const four = cp5(
      tbl(
        "C",
        ["Contradiction", "Claims", "Nature", "Severity", "Rationale"],
        ["None", "None", "None", "None", "None"],
        ["Leverage differs", "A vs B", "Numeric", "Material", "Two modules differ"],
      ),
      GAPS,
    );
    const found = issues(four);
    expect(found.total).toBe(4);
    expect(found.contradictions).toMatchObject({ state: "rows" });
    expect(
      found.contradictions.state === "rows" && found.contradictions.issues.map((i) => i.line),
    ).toHaveLength(1);
    const onlyNone = issues(
      cp5(
        tbl(
          "C",
          ["Contradiction", "Claims", "Nature", "Severity", "Rationale"],
          ["None", "None", "None", "None", "None"],
        ),
      ),
    );
    expect(onlyNone.contradictions.state).toBe("none");
    expect(onlyNone.total).toBe(0);
  });
  it("reads the handoff's own None row as a stated absence and draws no pip", () => {
    const none = cp5(
      tbl(
        "G",
        ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
        [
          "None",
          "Not supplied: None in this CP-5 review (integrity gaps)",
          "Not supplied: None in this CP-5 review (integrity gaps)",
          "Not supplied: None in this CP-5 review (integrity gaps)",
          "Not supplied: None in this CP-5 review (integrity gaps)",
          "Not supplied: None in this CP-5 review (integrity gaps)",
        ],
      ),
    );
    const found = issues(none);
    expect(found.total).toBe(0);
    expect(found.gaps.state).toBe("none");
    expect(found.contradictions.state).toBe("absent");
  });
  it("treats the synthetic Item | Value placeholders as no register, with their reason kept", () => {
    const found = issues(cp5Entry());
    expect(found.gaps.state).toBe("rows"); // G-16: was "absent"; the tracked CP-5 now has a register
    expect(found.contradictions.state).toBe("absent");
    expect(found.total).toBe(2); // G-16: was 0
    expect(found.placeholders).toEqual([{ line: 53, reason: "nothing to report" }]); // G-16: line 49 → 53, the fixture is rebuilt from the tracked CP-5 (lead lines)
  });
  it("refuses a duplicated register instead of choosing one", () => {
    const twice = cp5(CONTRADICTIONS, CONTRADICTIONS);
    expect(issues(twice).contradictions.state).toBe("duplicate");
    expect(issues(twice).total).toBe(0);
  });
  it("reads one physical register once when its headers satisfy both formats", () => {
    const mixed = tbl(
      "Gaps",
      [
        "Gap",
        "Why it matters",
        "Affected modules",
        "Severity",
        "Action",
        "ID",
        "Severity or disposition",
        "Affected conclusion or decision",
        "What remains unresolved and why it matters",
        "Required correction or evidence",
      ],
      [
        "Debt schedule missing",
        "Maturities unknown",
        "CP-1",
        "Critical",
        "Get debt schedule",
        "D1",
        "CRITICAL; Open",
        "Debt completeness",
        "No maturity dates",
        "Provide the schedule",
      ],
    );
    const read = issues(cp5(mixed));
    expect(read.gaps.state).toBe("rows");
    expect(read.total).toBe(1);
    expect(remediation(cp5(mixed))?.[0]?.action).toEqual({
      kind: "text",
      text: "Get debt schedule",
    });
  });
  it("lists the remediation actions in the handoff's order, with no priority of our own", () => {
    expect(remediation(full())?.map((item) => item.action)).toEqual([
      { kind: "text", text: "Obtain the signed debt schedule" },
      { kind: "text", text: "Re-check the cover ratio" },
      { kind: "gap", reason: "owner not named" },
    ]);
    expect(remediation(cp5(VERDICT))).toBeNull();
  });
  it("names modules in the affected list and keeps a stated report level", () => {
    const [first, second] = remediation(full()) ?? [];
    expect(first?.affected).toEqual(["Financial foundation", "Liquidity"]);
    expect(second?.affected).toEqual(["Fundamental credit"]);
  });
});

describe("module integrity", () => {
  it("reads one row per module with the shape of its result", () => {
    expect(moduleIntegrity(full())?.map((item) => [item.name, item.shape])).toEqual([
      ["Financial foundation", "filled"],
      ["Fundamental credit", "half"],
      ["Security selection", "slash"],
      ["Legal & covenants", "ring"],
    ]);
  });
  it("is absent when the table is", () => {
    expect(moduleIntegrity(cp5(VERDICT))).toBeNull();
  });
});

const render5 = renderValidationSlots;

describe("ClearanceLead", () => {
  it("draws the status word with its shape, the scope quietly and each issue as a row under its severity word", () => {
    const { container } = render5(full());
    const tile = screen.getByRole("region", { name: "Clearance" });
    expect(within(tile).getByRole("heading", { level: 3 }).textContent).toBe("Clearance");
    expect(tile.querySelector("[data-clearance]")?.textContent).toBe("Restricted");
    expect(within(tile).getByText("over the evaluated set")).toBeVisible();
    expect(tile.querySelector('[data-shape="half"]')).not.toBeNull();
    expect(
      within(tile).getByText("Evaluated set: Financial foundation, Fundamental credit"),
    ).toBeVisible();
    expect(within(tile).getByText("Not evaluated: Security selection")).toBeVisible();
    // The words in the handoff's order of first appearance: the gaps register comes first.
    const groups = [...tile.querySelectorAll("li[data-group]")];
    expect(groups.map((group) => group.getAttribute("data-group"))).toEqual([
      "Critical",
      "Minor",
      "Material",
    ]);
    const rows = (group: Element | undefined) =>
      [...(group?.querySelectorAll("li[data-issue]") ?? [])].map((row) => row.textContent);
    expect(rows(groups[0])).toEqual([
      "Gap · Debt schedule missingMaturities unknown",
      "Contradiction · Cash differsCash is stated twice",
    ]);
    expect(rows(groups[1])).toEqual(["Gap · Cover ratio datedStale"]);
    expect(rows(groups[2])).toEqual([
      "Gap · Owner unknownCannot assign",
      "Contradiction · Leverage differsTwo modules state different leverage",
    ]);
    expect(container.querySelectorAll('[data-pip="gap"]')).toHaveLength(3);
    expect(container.querySelectorAll('[data-pip="contradiction"]')).toHaveLength(2);
  });
  it("prints no count of issues: not as a figure, not in a label, not in the table view", () => {
    const { container } = render5(full());
    const tile = screen.getByRole("region", { name: "Clearance" });
    // G-17: the status is a chip, not a named image: the tile has no image, so no count label.
    expect(within(tile).queryAllByRole("img")).toEqual([]); // G-17
    expect(container.innerHTML).not.toMatch(
      /listed|Counted from|\d+ (?:issues|gaps|contradictions)/i,
    );
    fireEvent.click(within(tile).getByRole("button", { name: /Table view/ }));
    const tableView = within(within(tile).getByRole("table"));
    const row = within(tableView.getByRole("row", { name: /Minor.*Cover ratio dated/ }));
    expect(row.getByRole("rowheader", { name: "Minor" })).toBeVisible();
    expect(row.getByRole("cell", { name: "Gap: Cover ratio dated" })).toBeVisible();
    const cells = tableView.getAllByRole("cell").map((cell) => cell.textContent);
    expect(cells.join("|")).not.toMatch(/gaps \d|: \d|\b\d+ listed/);
    expect(
      [...tile.querySelectorAll("[data-group]")].some((group) => /^\d/.test(group.textContent)),
    ).toBe(false);
  });
  it("orders the severity words by first appearance in the handoff, whichever register is written first", () => {
    // Tables are built in the order the handoff writes them (the line numbers follow).
    const first = tbl(
      "T5B.3 Cross-module contradictions",
      ["Contradiction", "Claims", "Nature", "Severity", "Rationale"],
      ["Leverage differs", "A vs B", "Numeric", "Material", "Two modules differ"],
      ["Cash differs", "C vs D", "Numeric", "Critical", "Cash is stated twice"],
    );
    const second = tbl(
      "T5B.5 Integrity gaps",
      ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
      ["g1", "Debt missing", "w", "CP-1", "Critical", "Obtain it"],
      ["g2", "Cover dated", "w", "CP-2", "Minor", "Check it"],
    );
    const { container } = render5(cp5(first, second));
    expect(
      [...container.querySelectorAll("li[data-group]")].map((group) =>
        group.getAttribute("data-group"),
      ),
    ).toEqual(["Material", "Critical", "Minor"]);
  });
  it("draws one trace control per figure and no source reference on the page", () => {
    const { container } = render5(full());
    const links = screen.getAllByRole("link", { name: /Source for/ });
    expect(links).toHaveLength(14);
    expect(container.textContent).not.toMatch(/CP-5-GAP|T5B|\bCP-\d/);
  });
  it("lists the module integrity chips with a shape and a word each", () => {
    const { container } = render5(full());
    const chips = [...container.querySelectorAll("[data-module-result]")];
    expect(chips.map((chip) => chip.getAttribute("data-module-result"))).toEqual([
      "Evaluated: no finding",
      "Evaluated with findings",
      "Blocked upstream: not evaluated",
      "Something unexpected",
    ]);
    expect(
      chips.map((chip) => chip.querySelector("[data-shape]")?.getAttribute("data-shape")),
    ).toEqual(["filled", "half", "slash", "ring"]);
  });
  it("draws the remediation list in the module's order with severity and affected modules", () => {
    render5(full());
    const tile = screen.getByRole("region", { name: "Remediation" });
    expect(within(tile).getByRole("heading", { level: 3 }).textContent).toBe("Remediation");
    const items = [...tile.querySelectorAll("ol > li")].map((item) => item.textContent);
    expect(items[0]).toContain(
      "CriticalObtain the signed debt scheduleAffects: Financial foundation, Liquidity",
    );
    expect(items[1]).toContain("MinorRe-check the cover ratio");
    expect(items[2]).toContain("MaterialAction not supplied: owner not named");
    expect(tile.textContent).not.toMatch(/priority|first/i);
  });
  it("says the page could not read a list of issues, without inferring issue rows for the thin synthetic handoff", () => {
    // G-16: the thin handoff is the tracked CP-5 as it was before O-5 (no register).
    const thin = fixtureEntry(
      "CP-5",
      path.resolve(import.meta.dirname, "fixtures", "cp5_tracked_pre_g16.md"),
    );
    const { container } = render5(thin); // G-16: was render5(cp5Entry())
    expect(container.querySelectorAll("[data-pip]")).toHaveLength(0);
    expect(
      screen.getByText("This page could not read a list of gaps. It reads: nothing to report."),
    ).toBeVisible();
    expect(screen.queryByText("No issues are listed.")).toBeNull();
    // The thin handoff's bottom line is the header's: the status says only that none was read.
    expect(figureText()).not.toContain("The synthetic issuer shows one observed item.");
    expect(screen.getByText("This page could not read a clearance status.")).toBeVisible();
    expect(screen.getByText(/This page could not read the actions for the gaps\./)).toBeVisible();
  });
  it("says no issues are listed only when both registers state none", () => {
    const empty = (headers: string[]) =>
      tbl("R", headers, [
        "None",
        ...headers.slice(1).map(() => "Not supplied: None in this CP-5 review"),
      ]);
    render5(
      cp5(
        VERDICT,
        empty(["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"]),
        empty(["Contradiction", "Claims", "Nature", "Severity", "Rationale"]),
      ),
    );
    expect(screen.getByText("No issues are listed.")).toBeVisible();
    expect(screen.getByText(/No gap actions are listed\./)).toBeVisible();
    expect(screen.getAllByText("Restricted")[0]).toBeVisible();
  });
  it("treats a header-only register as unreadable", () => {
    const headings = ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"];
    render5(cp5(VERDICT, tbl("Gaps", headings)));
    expect(screen.getByText("This page could not read a list of gaps.")).toBeVisible();
    expect(screen.getByText("This page could not read the actions for the gaps.")).toBeVisible();
    expect(screen.queryByText("No gap actions are listed.")).toBeNull();
  });
  it("names the unread duplicate register rather than claiming an empty list", () => {
    const duplicate = { ...CONTRADICTIONS };
    render5(cp5(VERDICT, CONTRADICTIONS, duplicate));
    expect(
      screen.getByText(
        "This page found more than one list of contradictions and read none of them.",
      ),
    ).toBeVisible();
    expect(screen.queryByText("No issues are listed.")).toBeNull();
  });
  it("draws counts from the one register present and says the page could not read the other", () => {
    const { container } = render5(cp5(VERDICT, CONTRADICTIONS));
    expect(container.querySelectorAll("[data-pip]")).toHaveLength(2);
    expect(screen.getByText("This page could not read a list of gaps.")).toBeVisible();
  });
  it("shows a status that cites a source as a gap-free fallback, never the citation", () => {
    const { container } = render5(
      cp5(
        tbl("V", ["Item", "Value"], ["Status", "Restricted, see annual.pdf"]),
        text("Bottom line", "Evidence is thin."),
      ),
    );
    expect(container.textContent).not.toContain("annual.pdf");
    // The fallback is the header's bottom line: stated as unread here, not drawn a second time.
    expect(figureText()).not.toContain("Evidence is thin.");
    expect(screen.getByText("This page could not read a clearance status.")).toBeVisible();
  });
  it("wraps very long text and keeps a long action readable", () => {
    const long = "x".repeat(300);
    const { container } = render5(
      cp5(
        VERDICT,
        tbl(
          "G",
          ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
          ["g", "g", "w", "CP-1", "Critical", long],
        ),
      ),
    );
    const action = screen.getAllByText(long)[0] as HTMLElement;
    expect(action.className).toContain("wrap-anywhere");
    expect(container.querySelector("svg[width]")).not.toBeNull();
  });
  it("does not draw an invented use-restriction field", () => {
    const { container } = render5(full());
    expect(container.textContent).not.toMatch(/use restriction|committee use/i);
  });
  it("draws each issue's mark at a real size and keeps Material off the blue 'better' colour", () => {
    const { container } = render5(full());
    const marks = [...container.querySelectorAll("li[data-issue] > svg")];
    expect(marks).toHaveLength(5);
    for (const mark of marks) {
      expect(Number(mark.getAttribute("width"))).toBeGreaterThanOrEqual(14);
      expect(Number(mark.getAttribute("height"))).toBeGreaterThanOrEqual(14);
      expect(mark.getAttribute("class")).toContain("flex-none");
    }
    const material = container.querySelectorAll('[data-pip][data-severity="Material"]');
    expect(material).toHaveLength(2);
    for (const pip of material) {
      expect(pip.getAttribute("class")).not.toContain("fill-chart-1");
      expect(pip.getAttribute("class")).toContain("warning-mark");
    }
    const critical = container.querySelector('[data-pip][data-severity="Critical"]');
    expect(critical?.getAttribute("class")).toContain("fill-warning-mark");
    expect(critical?.getAttribute("class")).not.toBe(material[0]?.getAttribute("class"));
  });
});

describe("only exact words get a mark", () => {
  const result = (word: string) =>
    moduleIntegrity(
      cp5(
        tbl(
          "M",
          ["Module", "Head status", "CP-5 findings", "Result"],
          ["CP-1", "accepted", "None", word],
        ),
      ),
    )?.[0]?.shape;
  const status = (word: string) =>
    clearance(cp5(tbl("V", ["Item", "Value"], ["Status", `${word} over the evaluated set`])))
      ?.shape;
  it("gives a mark only to the three results the module writes", () => {
    expect(result("Evaluated: no finding")).toBe("filled");
    expect(result("Evaluated with findings")).toBe("half");
    expect(result("Blocked upstream: not evaluated")).toBe("slash");
    expect(result("Not blocked; no findings")).toBe("ring");
    expect(result("Not blocked")).toBe("ring");
    expect(result("Evaluated with findings, partly blocked")).toBe("ring");
  });
  it("gives a mark only to an exact status word; any other wording is drawn as written, neutral", () => {
    expect(status("Accepted")).toBe("filled");
    expect(status("Cleared")).toBe("filled");
    expect(status("Passed")).toBe("filled"); // G-17: the ruled role table has Passed green
    expect(status("Restricted")).toBe("half");
    expect(status("Accepted with restrictions")).toBe("ring");
    expect(status("Not restricted")).toBe("ring");
    expect(status("Not cleared")).toBe("ring");
    expect(status("Cleared pending review")).toBe("ring");
  });
  it("draws 'Accepted with restrictions' as written beside a neutral mark, never the cleared mark", () => {
    const { container } = render5(
      cp5(
        tbl(
          "V",
          ["Item", "Value"],
          ["Status", "Accepted with restrictions over the evaluated set"],
        ),
      ),
    );
    expect(container.querySelector("[data-clearance]")?.textContent).toBe(
      "Accepted with restrictions",
    );
    // G-17: the status is a chip; an unranked word is an outline chip, never the green one.
    expect(container.querySelector('[data-clearance] [data-role="green"]')).toBeNull(); // G-17
    expect(container.querySelector('[data-clearance] [data-role="outline"]')).not.toBeNull(); // G-17
  });
  it("sends an action or opening sentence that names a register id to Evidence", () => {
    const { container } = render5(
      cp5(
        tbl(
          "G",
          ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
          ["g", "g", "w", "CP-1", "Critical", "Resolve T5B.5 row 2 first"],
        ),
        text("Bottom line", "See T5B.8 for the verdict."),
      ),
    );
    expect(container.textContent).not.toMatch(/T5B/);
    expect(screen.getAllByText("Detail is in Evidence.").length).toBeGreaterThan(0);
  });
});

describe("titles and what the lead draws", () => {
  it("names each tile plainly, with no count and no ordering claim", () => {
    render5(full());
    const titles = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titles).toEqual(["Clearance", "Remediation"]);
  });
  it("declares the same slots even when the registers or map are absent", () => {
    expect(ClearanceLead.slots?.map(({ id }) => id)).toEqual([
      "clearance",
      "remediation",
      "support-map",
      "findings",
    ]);
  });
  it("uses the one gap tile when the status, the issues and the actions are all absent", () => {
    render5(cp5());
    expect(screen.getByText(/This page could not read a clearance status\./)).toBeVisible();
    expect(screen.getByText(/This page could not read the actions for the gaps\./)).toBeVisible();
    expect(screen.queryByRole("img")).toBeNull();
  });
});

describe("round 3 wording and text", () => {
  it("strips inline reference markers from an action and from an issue's text", () => {
    const { container } = render5(
      cp5(
        tbl(
          "G",
          ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
          [
            "g",
            "Leverage basis differs [E3]",
            "Two bases [E12, E14]",
            "CP-1",
            "Material",
            "Quote one basis [E3].",
          ],
        ),
      ),
    );
    expect(container.textContent).not.toMatch(/\[E\d/);
    expect(screen.getAllByText("Quote one basis.").length).toBeGreaterThan(0);
    expect(container.textContent).toContain("Leverage basis differs");
  });
  it("prints a module's head status without nested brackets", () => {
    const { container } = render5(full());
    const chip = container.querySelector('[data-module-result="Blocked upstream: not evaluated"]');
    expect(chip?.textContent).toContain("blocked up the input chain");
    expect(container.textContent).not.toMatch(/\(blocked \(|\)\)/);
  });
  it("draws a source dash reason as a dash, and says nothing 'from the handoff' or 'the module' in a kicker", () => {
    const { container } = render5(
      cp5(
        tbl(
          "G",
          ["Gap ID", "Gap", "Why it matters", "Affected modules", "Severity", "Action"],
          ["g", "A gap", "Why", "CP-1", "Minor", "Not supplied: source dash"],
        ),
      ),
    );
    expect(container.textContent).toContain("Action not supplied: —");
    expect(container.textContent).not.toMatch(/from the handoff/i);
    for (const kicker of container.querySelectorAll("h3 ~ *, p.text-caption"))
      expect(kicker.textContent).not.toMatch(/the module/i);
  });
});

describe("round 4 status text", () => {
  it("does not repeat the header's bottom line as the status when there is no verdict table", () => {
    render5(
      cp5(
        text(
          "Bottom line",
          "Cleared for the U.S. notes only. Committee use is restricted to the evaluated set.",
        ),
      ),
    );
    const clearanceTile = screen.getByRole("region", { name: "Clearance" });
    // The paragraph is the header's bottom line, whole there; the tile does not repeat it.
    expect(figureText()).not.toContain("Cleared for the U.S. notes only.");
    expect(
      within(clearanceTile).getByText("This page could not read a clearance status."),
    ).toBeVisible();
    expect(clearanceTile.textContent).not.toMatch(/opening sentence/i);
  });
  it("does not repeat a bottom line that carries a Basis line either", () => {
    render5(cp5(text("Bottom line", "Evidence is thin.\nBasis: the annual report")));
    expect(figureText()).toContain("This page could not read a clearance status.");
    expect(figureText()).not.toContain("Evidence is thin.");
  });
  it("draws the status as a chip, with no shape name in the visible text", () => {
    // G-17
    const { container } = render5(full());
    const tile = screen.getByRole("region", { name: "Clearance" });
    // G-17: the status chip (amber for the half shape) replaces the named image.
    const mark = tile.querySelector('[data-clearance] [data-role="amber"]');
    expect(mark).toHaveTextContent(/^Restricted$/);
    // Visible text: everything but screen-reader-only spans, and SVG labels are not text.
    expect(container.textContent).not.toMatch(/half-filled circle|filled circle|struck circle/);
    for (const hidden of container.querySelectorAll(".sr-only"))
      expect(hidden.textContent).not.toMatch(/circle/);
  });
});

// Verbatim from the replayed TDG handoff: the clearance is one sentence, the gaps register has
// its own headings and a severity written "CRITICAL; Open".
const REAL_CLEARANCE =
  "CLEARANCE DECISION: Fail. Critical Issues: 1. Material Issues: 1. Minor Issues: 1. Committee Use: Blocked.";
const REAL_GAPS = tbl(
  "Gaps",
  [
    "ID",
    "Severity or disposition",
    "Affected conclusion or decision",
    "What remains unresolved and why it matters",
    "Required correction or evidence",
    "Responsible discipline",
    "Use before correction",
    "Source",
  ],
  [
    "CP5-001",
    "CRITICAL; Open",
    "Binding legal capacity and independently established compliance",
    "Summary-based arithmetic is presented with contractual force. Applicable definitions, conditions and other baskets can change the binding constraint, affecting creditor rights and refinancing/extraction conclusions",
    "Withdraw binding/compliant labels for the illustrations, or substantiate through executed agreements, definitions, usage and legal review; distinguish issuer-reported historical compliance",
    "Legal analysis and legal counsel",
    "No reliance on affirmative capacity conclusions; overall committee clearance withheld pending correction and re-review",
    "Legal & covenants (CP-4); TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, pages 61\u201362",
  ],
  [
    "CP5-002",
    "MATERIAL; Open",
    "Verified absence of a controlling shareholder",
    "Holder counts and absence of ownership detail do not establish dispersed control. The affirmative characterization in Business & governance and Fundamental credit exceeds the supplied evidence; no separate support or sponsor benefit is assumed",
    "Replace the fact characterization with an explicitly unestablished control conclusion or provide dated beneficial-ownership and voting-control evidence",
    "Governance analysis",
    "No reliance on the no-controller statement; observed distribution behavior remains separately supported",
    "Business & governance (CP-1A); Fundamental credit (CP-2); TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 39; TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 79",
  ],
  [
    "CP5-003",
    "MINOR; Open",
    "Isolated compensation-only sensitivity explanation",
    "Approximately 0.39x does not match the specified formula. The main normalization remains unchanged and Security selection excludes this isolated sensitivity, so no investment consequence is attributed to the mismatch",
    "Align the prose and calculation; do not silently substitute a different denominator",
    "Earnings analysis",
    "Principal normalization may remain descriptive; do not reuse the isolated explanatory value",
    "Earnings quality (CP-1D); Security selection (CP-3); calculation A09",
  ],
);

describe("the replayed handoff's shapes", () => {
  it("reads the clearance sentence the module wrote, not a verdict table", () => {
    render5(cp5(text("Clearance decision", REAL_CLEARANCE), REAL_GAPS));
    const tile = screen.getByRole("region", { name: "Clearance" });
    expect(within(tile).getAllByText("Fail").length).toBeGreaterThan(0);
    expect(tile.textContent).toContain("Committee Use: Blocked."); // G-16: O-6, the written counts are not drawn
    expect(tile.textContent).not.toContain("could not read a clearance status");
  });
  it("reads the gaps register under the module's own headings, severity as written", () => {
    render5(cp5(text("Clearance decision", REAL_CLEARANCE), REAL_GAPS));
    const tile = screen.getByRole("region", { name: "Clearance" });
    expect(tile.textContent).not.toContain("could not read a list of gaps");
    const groups = [...tile.querySelectorAll("[data-group]")].map((g) =>
      g.getAttribute("data-group"),
    );
    expect(groups).toEqual(["CRITICAL; Open", "MATERIAL; Open", "MINOR; Open"]);
    expect(tile.textContent).toContain(
      "Binding legal capacity and independently established compliance",
    );
    expect(tile.textContent).toContain("Verified absence of a controlling shareholder");
    const remediation = screen.getByRole("region", { name: "Remediation" });
    expect(remediation.textContent).toContain(
      "Withdraw binding/compliant labels for the illustrations",
    );
    expect(remediation.textContent).not.toContain("could not read the actions");
  });
});

it("reads the whole replayed handoff: its clearance sentence and its three gaps", () => {
  render5(fixtureEntry("CP-5", path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md")));
  const tile = screen.getByRole("region", { name: "Clearance" });
  expect(tile.textContent).toContain("Committee Use: Blocked.");
  const groups = [...tile.querySelectorAll("[data-group]")].map((g) =>
    g.getAttribute("data-group"),
  );
  // The register's other four rows keep their own dispositions, as written (7 rows in all).
  expect(groups.slice(0, 3)).toEqual(["CRITICAL; Open", "MATERIAL; Open", "MINOR; Open"]);
  expect(groups).toHaveLength(7);
  expect(groups).toContain("Review boundary; no additional exception assigned");
});

it("draws no module-written severity count in the clearance card, in either view", () => {
  render5(fixtureEntry("CP-5", path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md")));
  const tile = () => screen.getByRole("region", { name: "Clearance" });
  const chips = () =>
    Object.fromEntries(
      // G-17: the counts are chips ("Critical 1"), not dt/dd rows.
      within(tile())
        .getAllByRole("button", { name: /^(?:Critical|Material|Minor|Scope limit)\s*\d+$/ })
        .map((chip): [string, string] => {
          const [, word = "", count = ""] = /^(.*?)\s*(\d+)$/.exec(chip.textContent.trim()) ?? []; // G-17
          return [word, count];
        }),
    );
  const clean = () => {
    expect(tile().textContent).not.toMatch(/(critical|material|minor) issues:\s*\d/i);
    expect(tile().textContent).toContain("Committee Use: Blocked");
  };
  clean();
  expect(chips()).toMatchObject({ Critical: "1", Material: "1", Minor: "5" });
  fireEvent.click(within(tile()).getByRole("button", { name: /Table view: Clearance status/ }));
  clean();
});

// The replayed handoff writes no contradictions register: its "Map: support and contradiction" table
// is the module's account, so the page states no failure. The gaps register's "Affected conclusion or
// decision" column is the remediation table's "Affects"; the paragraph under the clearance decision is
// drawn with the clearance tile. Expected strings typed by hand from the handoff (fixtures/cp5_tdg_replay.md).
describe("the replayed handoff's open items", () => {
  const replay = () =>
    render5(
      fixtureEntry("CP-5", path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md")),
    );
  it("does not say the page could not read contradictions when the module wrote a map and no register", () => {
    replay();
    expect(screen.getByRole("region", { name: "Clearance" }).textContent).not.toContain(
      "could not read a list of contradictions",
    );
  });
  it("still says it when neither a register nor a map is written", () => {
    render5(cp5(text("Clearance decision", REAL_CLEARANCE), REAL_GAPS));
    expect(screen.getByRole("region", { name: "Clearance" }).textContent).toContain(
      "could not read a list of contradictions",
    );
  });
  it("fills the remediation table's Affects column as the gaps register wrote it", () => {
    replay();
    const tile = screen.getByRole("region", { name: "Remediation" });
    fireEvent.click(within(tile).getByRole("button", { name: /Table view/ }));
    const rows = within(tile).getAllByRole("row");
    expect(rows[1]).toHaveTextContent(
      "Binding legal capacity and independently established compliance",
    );
    expect(rows[6]).toHaveTextContent(
      "Actionable valuation, agency triggers, peer comparison and recovery",
    );
  });
  it("draws the clearance paragraph with the clearance tile", () => {
    replay();
    expect(screen.getByRole("region", { name: "Clearance" }).textContent).toContain(
      "The legal-capacity exception prevents overall approval; it does not establish an issuer covenant breach.",
    );
  });
});
