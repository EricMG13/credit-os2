import path from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { fixtureEntry, sectionsOf } from "./markdown.fixture";
import { renderValidationPage } from "./validation.fixture";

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

const region = (name: string) => screen.getByRole("region", { name });
const records = () => within(region("Statements and records"));
const navLabels = () =>
  within(screen.getByRole("list", { name: "On this page" }))
    .getAllByRole("button")
    .map((button) => button.textContent.trim());

it.each([
  ["TransDigm replay", replay],
  ["Northbridge synthetic", proof],
])("puts the bottom line, fixed slots and Records in the same order for %s", (_scope, load) => {
  const { container } = renderValidationPage(load());
  expect(navLabels()).toEqual([
    "Bottom line",
    "Clearance",
    "Remediation",
    "Support map",
    "Findings",
    "Records",
  ]);
  const headings = [...container.querySelectorAll("h2, h3")].map((heading) => heading.textContent);
  expect(headings.indexOf("Bottom line")).toBeLessThan(headings.indexOf("Clearance"));
  expect(within(region("Support and contradiction map")).getAllByText(/Supports/)[0]).toBeVisible();
  expect(screen.queryByText("Confidence inputs")).not.toBeInTheDocument();
  fireEvent.click(records().getByRole("button", { name: "Show records" }));
  expect(records().getByRole("link", { name: "Confidence inputs" })).toBeVisible();
});

it("keeps the clearance counts, open exceptions and separately preserved dispositions traceable", () => {
  const { container } = renderValidationPage(replay());
  const clearance = region("Clearance");
  expect(clearance.querySelector("[data-clearance]")).toHaveTextContent(/^Fail$/);
  expect(clearance).toHaveTextContent(
    "Critical Issues: 1. Material Issues: 1. Minor Issues: 1. Committee Use: Blocked.",
  );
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
  renderValidationPage(proof());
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
  // G-4: Key findings leads are always open; "Read more" opens the full paragraphs.
  expect(findings.getByText("Interest cover is thin at 3.1x")).toBeVisible();
  fireEvent.click(findings.getByRole("button", { name: "Read more" }));
  expect(findings.getByText("The synthetic issuer's cover is thin at 3.1x.")).toBeVisible();
  const minor = within(clearance).getByRole("button", {
    name: "Show sources for the recorded minor count",
  });
  expect(minor.parentElement).toHaveTextContent("Minor1");
  fireEvent.click(minor);
  expect(screen.getByRole("dialog")).toHaveTextContent("MINOR");
});

it("keeps unavailable clearance, the written register gap and authored counts in Table view", () => {
  renderValidationPage(proof());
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

  for (const [severity, value, line] of [
    ["Critical", "0", 45],
    ["Material", "0", 46],
    ["Minor", "1", 47],
  ] as const) {
    const row = within(table.getByRole("row", { name: new RegExp(severity) }));
    expect(row.getByRole("cell", { name: value })).toBeVisible();
    fireEvent.click(
      row.getByRole("button", {
        name: `Show sources for the recorded ${severity.toLowerCase()} count`,
      }),
    );
    const drawer = within(screen.getByRole("dialog"));
    expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      `/report/run#evidence/fixture%2FCP-5~${identity.sha256}-${String(line)}`,
    );
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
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
  const scope = within(clearance.getByRole("row", { name: /^Scope\b/ }));
  expect(
    scope.getByRole("cell", {
      name: /Critical Issues: 1.*Material Issues: 1.*Minor Issues: 1.*Committee Use: Blocked/,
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
