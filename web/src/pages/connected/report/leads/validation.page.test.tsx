import path from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { fixtureEntry, sectionsOf } from "./markdown.fixture";
import { renderValidationPage } from "./validation.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

const identity = { sha256: "a".repeat(64) };
const replay = () =>
  fixtureEntry(
    "CP-5",
    path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md"),
    identity,
  );
const proof = () =>
  fixtureEntry(
    "CP-5",
    path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-5.md"),
    identity,
  );

// G-16: these two tests read the tracked CP-5 as it was before O-5 (no verdict, no register).
const oldTracked = () =>
  fixtureEntry(
    "CP-5",
    path.resolve(import.meta.dirname, "fixtures", "cp5_tracked_pre_g16.md"),
    identity,
  );

const region = (name: string) => regionNamed(name); // G-6
const records = () => within(region("Statements and records"));
const navLabels = () =>
  within(screen.getByRole("list", { name: "On this page" }))
    .getAllByRole("button")
    .map((button) => button.textContent.trim());

it("gives the evidence map a full row and pairs clearance with remediation on wide desks", () => {
  renderValidationPage(replay());
  expect(document.getElementById("module-slot-clearance")?.parentElement).toHaveClass(
    "lg:col-span-6",
  );
  expect(document.getElementById("module-slot-remediation")?.parentElement).toHaveClass(
    "lg:col-span-6",
  );
  expect(document.getElementById("module-slot-support-map")?.parentElement).toHaveClass(
    "col-span-12",
  );
});

it.each([
  [
    "TransDigm replay",
    replay,
    [
      "Bottom line",
      "Key findings",
      "Counter-case",
      "Clearance",
      "Remediation",
      "Support map",
      "Commentary",
      "Records",
    ],
  ],
  [
    "Northbridge synthetic",
    proof,
    [
      "Bottom line",
      "Key findings",
      "Counter-case",
      "Clearance",
      "Remediation",
      "Support map",
      "Records",
    ],
  ],
])(
  "puts the bottom line, narrative, fixed slots and Records in order for %s",
  (_scope, load, expectedNav) => {
    const { container } = renderValidationPage(load());
    expect(document.getElementById("module-slot-findings")).toBeNull();
    expect(navLabels()).toEqual(expectedNav);
    const headings = [...container.querySelectorAll("h2, h3")].map(
      (heading) => heading.textContent,
    );
    expect(headings.indexOf("Bottom line")).toBeLessThan(headings.indexOf("Clearance"));
    expect(
      within(region("Support and contradiction map")).getAllByText(/Supports/)[0],
    ).toBeVisible();
    expect(screen.queryByText("Confidence inputs")).not.toBeInTheDocument();
    fireEvent.click(records().getByRole("button", { name: "Show records" }));
    expect(records().getByRole("link", { name: "Confidence inputs" })).toBeVisible();
  },
);

it("keeps the clearance counts, open exceptions and separately preserved dispositions traceable", () => {
  const { container } = renderValidationPage(replay());
  const clearance = region("Clearance");
  expect(clearance.querySelector("[data-clearance]")).toHaveTextContent(/^Fail$/);
  expect(clearance).toHaveTextContent("Committee Use: Blocked."); // G-16: O-6, the written counts are not drawn
  expect(clearance).toHaveTextContent("it does not establish an issuer covenant breach");
  expect(clearance.querySelectorAll("[data-issue]")).toHaveLength(3);
  expect(clearance.querySelectorAll("[data-disposition]")).toHaveLength(4);
  expect(clearance).toHaveTextContent(
    "USD 57.89 million and issuer approximately USD 30 million per 100 bp are not reconciled",
  );
  expect(region("Remediation").querySelectorAll("[data-action-line]")).toHaveLength(7);
  expect(container.textContent).not.toMatch(/tdg-20240930\.htm\.jsonl|CP5-00[123]/);

  fireEvent.click(
    within(region("Remediation")).getByRole("button", {
      name: "Show sources for remediation of Binding legal capacity and independently established compliance",
    }),
  );
  const drawer = screen.getByRole("dialog");
  expect(drawer).toHaveTextContent("Withdraw binding/compliant labels for the illustrations");
  expect(drawer).toHaveTextContent("tdg-20240930.htm.jsonl");
  expect(drawer).toHaveTextContent("CP5-001");
});

it("preserves the Northbridge register gap and written 3.1x without inferring clearance", () => {
  renderValidationPage(oldTracked()); // G-16: proof() now has a verdict and a register
  const clearance = region("Clearance");
  expect(clearance.querySelector("[data-clearance]")).toBeNull();
  expect(clearance.querySelector("[data-issue]")).toBeNull();
  expect(clearance).not.toHaveTextContent("No issues are listed.");
  fireEvent.click(within(clearance).getByRole("button", { name: /sources.*gap/i }));
  expect(screen.getByRole("dialog")).toHaveTextContent("nothing to report");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

  fireEvent.click(within(region("Remediation")).getByRole("button", { name: /sources.*gap/i }));
  const register = screen.getByRole("dialog");
  expect(register).toHaveTextContent("nothing to report");
  expect(within(register).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/run#evidence/fixture%2FCP-5~${identity.sha256}-53`,
  );
  fireEvent.keyDown(register, { key: "Escape" });

  const findings = within(region("Findings"));
  // 2026-12-08 ruling: Key findings leads AND supporting paragraphs render openly without Read more.
  expect(findings.getByText("Interest cover is thin at 3.1x")).toBeVisible();
  const item = within(
    findings.getByText("Interest cover is thin at 3.1x").closest("li") as HTMLElement,
  );
  expect(item.getByText("The synthetic issuer's cover is thin at 3.1x.")).toBeVisible();
  expect(item.queryByRole("button", { name: "Read more" })).toBeNull();
  // G-16: the count is the reader's (an explicit "None." gap section: 0), not the written Minor 1
  // G-17: the count is the Minor chip
  expect(within(clearance).getByRole("button", { name: /^Minor\s*0$/ })).toBeVisible(); // G-16: was the written Minor 1
});

it("keeps unavailable clearance, the written register gap and reader counts in Table view", () => {
  // G-16: title was "…and authored counts…"
  renderValidationPage(oldTracked()); // G-16: proof() now has a verdict and a register
  const clearance = within(region("Clearance"));
  fireEvent.click(clearance.getByRole("button", { name: /Table view: Clearance status/ }));
  const table = within(clearance.getByRole("table"));
  const status = within(table.getByRole("row", { name: /Status/ }));
  fireEvent.click(status.getByRole("button", { name: /sources.*gap/i }));
  expect(screen.getByRole("dialog")).toHaveTextContent(
    "This page could not read a clearance status.",
  );
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

  const gaps = within(table.getByRole("row", { name: /Gap register/ }));
  fireEvent.click(gaps.getByRole("button", { name: /sources.*gap/i }));
  const register = within(screen.getByRole("dialog"));
  expect(register.getByText("Not supplied: nothing to report")).toBeVisible();
  expect(register.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/run#evidence/fixture%2FCP-5~${identity.sha256}-53`,
  );
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

  for (const severity of ["Critical", "Material", "Minor"]) {
    // G-16: was written counts 0, 0, 1 with traces
    const row = within(table.getByRole("row", { name: new RegExp(severity) }));
    expect(row.getByRole("cell", { name: "0" })).toBeVisible(); // G-16: reader count, no written trace
  }
});

it("does not choose a standard None register over a second register in the legacy schema", () => {
  const entry = proof();
  entry.sections = sectionsOf(`## Findings
### Bottom line
Committee use is limited.

### Integrity gaps
| Gap | Why it matters | Affected modules | Severity | Action |
| --- | --- | --- | --- | --- |
| None | – | – | – | – |

## Gaps
| ID | Severity or disposition | Affected conclusion or decision | What remains unresolved and why it matters | Required correction or evidence |
| --- | --- | --- | --- | --- |
| Test-01 | CRITICAL; Open | Binding capacity | Governing agreement missing | Obtain the executed agreement |
`);
  renderValidationPage(entry);
  const remediation = within(region("Remediation"));
  expect(remediation.queryByText("No gap actions are listed.")).toBeNull();
  fireEvent.click(remediation.getByRole("button", { name: /sources.*gap/i }));
  const drawer = screen.getByRole("dialog");
  expect(drawer).toHaveTextContent(
    "This page found more than one list of gap actions and read none of them.",
  );
  expect(drawer).not.toHaveTextContent("Obtain the executed agreement");
});

it("links the replay's Clearance Scope row to the complete decision on line 155", () => {
  renderValidationPage(replay());
  const clearance = within(region("Clearance"));
  fireEvent.click(clearance.getByRole("button", { name: /Table view: Clearance status/ }));
  const scope = within(clearance.getByRole("row", { name: /^Scope\b(?! limit)/ })); // O-7
  expect(
    scope.getByRole("cell", {
      name: /^Committee Use: Blocked\.$/, // G-16: O-6, the written counts are not drawn
    }),
  ).toBeVisible();
  fireEvent.click(scope.getByRole("button", { name: "Show sources for Scope" }));
  const drawer = within(screen.getByRole("dialog"));
  expect(drawer.getByText(/CLEARANCE DECISION: Fail.*Committee Use: Blocked/)).toBeVisible();
  expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/run#evidence/fixture%2FCP-5~${identity.sha256}-155`,
  );
});

it("links each table verdict detail to its own written row", () => {
  const entry = proof();
  entry.sections = sectionsOf(`## Findings
### Bottom line
Committee use is restricted.

### Integrity verdict
| Item | Value |
| --- | --- |
| Status | Restricted over the evaluated set |
| Evaluated set | CP-1, CP-2 |
| Not evaluated | CP-3 |
| Scope | Covers the evaluated analyses only. |
`);
  renderValidationPage(entry);
  const clearance = within(region("Clearance"));
  fireEvent.click(clearance.getByRole("button", { name: /Table view: Clearance status/ }));
  for (const [label, value, line] of [
    ["Evaluated set", "Financial foundation, Fundamental credit", 9],
    ["Not evaluated", "Security selection", 10],
    ["Scope", "Covers the evaluated analyses only.", 11],
  ] as const) {
    const row = within(clearance.getByRole("row", { name: new RegExp(`^${label}\\b`) }));
    expect(row.getByRole("cell", { name: value })).toBeVisible();
    fireEvent.click(row.getByRole("button", { name: `Show sources for ${label}` }));
    const drawer = within(screen.getByRole("dialog"));
    expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      `/report/run#evidence/fixture%2FCP-5~${identity.sha256}-${String(line)}`,
    );
    expect(screen.getByRole("dialog")).toHaveTextContent(value);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  }
});

it.each([false, true])(
  "U16-06 omits a remediation scaffold with explicit zero gap source=%s",
  (statedZero) => {
    const entry = proof();
    const kept = ["Findings", "Bottom line", "Key findings", "Clearance verdict"];
    entry.sections = entry.sections.filter(
      ({ heading }) => kept.includes(heading) || (statedZero && heading === "Gaps"),
    );
    renderValidationPage(entry);
    const clearance = within(region("Clearance"));
    expect(clearance.getByText("Restricted", { exact: true, selector: "span" })).toBeVisible();
    // The Table view stays mounted (hidden) beside the Figure and repeats the Scope cell, so the
    // visible scope is selected by its element, as the Restricted badge above is.
    expect(
      clearance.getByText("Synthetic review only", { exact: true, selector: "p" }),
    ).toBeVisible();
    const severities = clearance.queryByRole("group", { name: "Gaps by severity" });
    if (statedZero) {
      if (!severities) throw new Error("The explicit zero source must keep the severity counts");
      const counts = within(severities);
      expect(counts.getAllByRole("button")).toHaveLength(4);
      for (const severity of ["Critical", "Material", "Minor", "Scope limit"]) {
        expect(
          counts.getByRole("button", { name: new RegExp(`^${severity}\\s*0$`, "u") }),
        ).toBeVisible();
      }
    } else {
      expect(severities).toBeNull();
    }
    expect(screen.getByText("Interest cover is thin at 3.1x", { exact: true })).toBeVisible();
    expect.soft(screen.queryByRole("region", { name: /^Remediation$/u })).toBeNull();
    expect.soft(navLabels()).not.toContain("Remediation");
  },
);
