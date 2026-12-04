// D165: the portfolio limits chart draws no register row id and no module code in a limit's name.
// SYNTHETIC publication; the names are the reviewer's probe q8.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { context, date, folder, open, publication, table, text } from "./purposeReport.fixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HEADERS = ["Limit", "Current exposure", "Proposed exposure", "Limit value"];
const GATE = ["Input", "Available / Missing", "Source", "Limitation", "Portfolio Impact"];
const NOT_SHOWN = "No portfolio limits chart is shown in this report.";

function openWithLimit(name: string) {
  const { snapshot, run, add } = publication("portfolio_decision");
  const gate = ["Holdings and denominator", `Available for${date}`, "Fixture", "Dated", "Dated"];
  add("CP-3", [
    context("Findings"),
    text("Portfolio view", "The fund holds two notes.", 12),
    table("T3C.1 — Portfolio Input Gate", GATE, [gate], 30),
  ]);
  const basis = `Compliance monitor dated ${date}.`;
  const committee = add("CP-6", [
    context("Findings"),
    text("Bottom line", "Evaluate."),
    table(
      "Chart data: portfolio limits",
      [...HEADERS, "Reporting unit", "Basis and limitation"],
      [[name, "2.37", "2.40", "2.50", "% NAV", basis]],
    ),
  ]);
  const output = snapshot.workspace.outputs[committee.id];
  if (!output) throw new Error("Missing fixture");
  output.charts = [{ kind: "limits", title: "Portfolio limits", table: 20 }];
  const { id, sha256 } = committee;
  const held = { scope: "committee", state: "withheld", reason: "Requires more work." } as const;
  run.actionTreatment = { "CP-6": { output: id, sha256, ...held } };
  const observed = { folder, output: id, sha256, asOf: date, tableLines: [20] };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ basis: observed })));
  return open(snapshot, "portfolio-decision");
}

const chart = () => screen.findByRole("figure", { name: "Portfolio exposure and limits" });

it("leaves a bracket that only cites a row out of a limit name", async () => {
  openWithLimit("Single issuer (T3C.2.r01)");
  expect(await chart()).toHaveTextContent("Single issuer");
  expect(document.body.textContent).not.toMatch(/T3C\.2/);
});

it("draws a module code in a limit name as the module's name", async () => {
  openWithLimit("Single issuer (CP-6 cap)");
  expect(await chart()).toHaveTextContent(/Single issuer \([A-Z][^)]+ cap\)/);
  expect(document.body.textContent).not.toMatch(/CP-6/);
});

for (const name of ["Single issuer per T3C.2.r01", "Single issuer (CP-99 cap)"])
  it(`states that no limits chart is shown for the name "${name}"`, () => {
    const { container } = openWithLimit(name);
    expect(screen.getByText(NOT_SHOWN)).toBeVisible();
    expect(screen.queryByRole("figure")).toBeNull();
    expect(container.textContent).not.toMatch(/T3C\.2|CP-99/);
  });
