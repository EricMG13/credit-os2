import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectedRun } from "../api";
import type { PublishedRun, ScriptCheckOutcome, Snapshot } from "../publishedReport";
import { Disclosure } from "./evidenceKit";
import { AssumptionsByCase } from "./ForecastAssumptions";
import { RunHistory } from "./History";
import { ReportRecord } from "./Record";
import { ScriptChecks } from "./ScriptChecks";

// D646 inventory at 7846838d5. No name groups or onToggle handlers.
// Module records: filtered open, unfiltered closed; hashes always closed. Both turn
// a group-open/record chevron. Forecast: closed with a group-open chevron. History: closed.
// Script check outcomes: open follows status and count, with a group-open chevron.
// Evidence: open follows its arrival prop; the id and tab stop are used by address navigation.
const files = [
  "Record.tsx",
  "ForecastAssumptions.tsx",
  "History.tsx",
  "ScriptChecks.tsx",
  "evidenceKit.tsx",
];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each(files)("D646: %s migrates to the shared disclosure kit", (file) => {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  expect.soft(source.match(/<details\b/u), file + " still renders a native disclosure").toBeNull();
  expect
    .soft(source.match(/\bmotion-none\b/u), file + " still opts out of disclosure motion")
    .toBeNull();
  expect(
    source.match(/\bfrom\s+["'][^"']*\/kit\/Expanding["']/u),
    file + " must use the shared kit",
  ).not.toBeNull();
});

function disclosure(name: string | RegExp, open: boolean) {
  expect(screen.getAllByText(name, { exact: true }).length).toBeGreaterThan(0);
  const label = typeof name === "string" ? name : name.source;
  const triggers = screen.queryAllByRole("button", { name });
  const [trigger] = triggers;
  if (!trigger) throw new Error("D646: missing disclosure button named " + label);
  expect(triggers).toHaveLength(1);
  expect(trigger.tagName).toBe("BUTTON");
  expect(trigger).toHaveAttribute("aria-expanded", String(open));
  const id = trigger.getAttribute("aria-controls");
  const panel = id && document.getElementById(id);
  if (!panel) throw new Error(label + " must control a mounted panel");
  if (open) expect(panel).not.toHaveAttribute("hidden");
  else expect(panel).toHaveAttribute("hidden", "until-found");
  return { trigger, panel };
}

async function exercise(
  { trigger, panel }: ReturnType<typeof disclosure>,
  initiallyOpen: boolean,
  text: string,
) {
  const content = within(panel).getByText(text, { exact: true });
  if (initiallyOpen) expect(content).toBeVisible();
  else expect(content).not.toBeVisible();

  async function expectOpen(open: boolean) {
    expect(trigger).toHaveAttribute("aria-expanded", String(open));
    expect(trigger).toHaveAttribute("aria-controls", panel.id);
    expect(document.getElementById(panel.id)).toBe(panel);
    await waitFor(() => {
      if (open) {
        expect(panel).not.toHaveAttribute("hidden");
        expect(content).toBeVisible();
      } else {
        expect(panel).toHaveAttribute("hidden", "until-found");
        expect(content).toBeInTheDocument();
        expect(content).not.toBeVisible();
      }
    });
  }

  if (!initiallyOpen) {
    fireEvent.click(trigger);
    await expectOpen(true);
  }
  fireEvent.click(trigger);
  await expectOpen(false);
  fireEvent(panel, new Event("beforematch", { bubbles: true }));
  await expectOpen(true);
}

const run: PublishedRun = {
  folder: "current",
  issuer: "Sample issuer",
  title: "Full credit assessment",
  period: "FY2026",
  asOf: "2026-03-31",
  pathway: "full",
  modules: {},
  history: { modules: ["CP-1"], earlierFormat: false, earlierMethods: false },
  record: { steps: [{ module: "CP-1", started: "2026-03-31T09:00:00Z" }] },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: {
      hashes: [{ name: "filing.pdf", sha256: "a".repeat(64) }],
      instructions: [],
      calls: [],
      cap: null,
    },
  },
};

async function drawRecord(module?: string) {
  const activity: ConnectedRun = {
    id: "current",
    issuer_name: "Sample issuer",
    as_of: "2026-03-31",
    pathway: "full",
    status: "finished",
    reason: "",
    modules: [],
    observed_at: "2026-03-31T09:01:00Z",
    execution: "synthetic",
    cap: null,
    spent: null,
    events: [],
  };
  vi.stubGlobal("fetch", (path: string) => {
    expect(path).toBe("/connected/activity/current");
    return Promise.resolve(Response.json(activity));
  });
  render(<ReportRecord run={run} entries={[]} mode="synthetic" module={module} />);
  await screen.findByText("Approved summary limits were not recorded for this run.");
}

it.each([
  { label: "unfiltered", module: undefined, open: false },
  { label: "filtered", module: "CP-1", open: true },
])("D646: ModuleRecords starts $label with expanded=$open", async ({ module, open }) => {
  await drawRecord(module);
  await exercise(disclosure("Financial foundation", open), open, "Started and accepted");
});

it("D646: RecordedHashes is closed by default and keeps the recorded hash", async () => {
  await drawRecord();
  await exercise(disclosure("Recorded file hashes", false), false, "a".repeat(64));
});

it("D646: AssumptionsByCase keeps its recorded drivers closed by default", async () => {
  render(
    <AssumptionsByCase
      document={{
        years: [{ year: 2026 }],
        base_drivers: { revenue_growth: { values: ["0.05"], rationale: "Signed contracts" } },
      }}
    />,
  );
  await exercise(
    disclosure("Recorded drivers, rationale and limitations", false),
    false,
    "Signed contracts",
  );
});

it("D646: ModulesRun starts closed and retains the run's module names", async () => {
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: { runs: { current: run }, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  };
  render(<RunHistory snapshot={snapshot} run={run} issuer="Sample issuer" />);
  await exercise(disclosure("1 module run", false), false, "Financial foundation");
});

it.each([
  ["agreed", 20, true],
  ["agreed", 21, false],
  ["not checked", 1, false],
  ["disagreed", 1, true],
  ["unrecognised", 1, true],
] as const)(
  "D646: OutcomeGroup %s with %i outcomes defaults to expanded=%s",
  async (status, count, open) => {
    const outcomes: ScriptCheckOutcome[] = Array.from({ length: count }, (_, index) => ({
      status,
      figure: null,
      register: "R" + String(index + 1),
      row: null,
      reason: null,
      script: null,
      stated: null,
      recomputed: null,
      recomputedLabel: null,
      tolerance: null,
      unit: null,
    }));
    render(
      <ScriptChecks
        records={[
          {
            module: "CP-1",
            attempt: 1,
            response: null,
            counts: [{ status, n: count }],
            scripts: [],
            outcomes,
          },
        ]}
      />,
    );
    const name = new RegExp("^" + status + " · " + String(count) + "\\b", "u");
    const { trigger, panel } = disclosure(name, open);
    const heading = screen.getByRole("heading", { level: 4, name });
    expect(heading.tagName).toBe("H4");
    expect(heading.closest("button")).toBeNull();
    expect(heading).toContainElement(trigger);
    await exercise({ trigger, panel }, open, "R1");
  },
);

it.each([
  ["evidence-record-run", "Show the run record", "Calls, cap, spend, models and comparison", false],
  [
    "evidence-record-notes",
    "Show model notes, limitations and assumption registers",
    "1 model, as recorded for the forecast",
    true,
  ],
] as const)("D646: Disclosure retains the focusable #%s address", async (id, title, hint, open) => {
  render(
    <Disclosure id={id} title={title} hint={hint} open={open}>
      <p>Recorded evidence</p>
    </Disclosure>,
  );
  const view = disclosure(new RegExp("^" + title, "u"), open);
  const target = document.getElementById(id);
  if (!target) throw new Error("Missing Evidence address #" + id);
  expect(target).toHaveAttribute("tabindex", "-1");
  expect(target).toContainElement(view.trigger);
  target.focus();
  expect(target).toHaveFocus();
  await exercise(view, open, "Recorded evidence");
});
