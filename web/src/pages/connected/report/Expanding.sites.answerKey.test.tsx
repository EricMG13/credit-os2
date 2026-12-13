import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedChanges, PublishedRun, Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";
import { ReportChanges } from "./Changes";
import { ForecastPlanningGrid } from "./ForecastPlanningGrid";

// D646 site inventory, from 650aea79f. None uses a name group or a local [open]/group-open style.
// ForecastPlanningGrid: closed, uncontrolled; no handler. Keeps its focus-visible summary and notes.
// Calendar: open at >=641px, closed below. Controlled by matchMedia and onToggle; its HTMLDetailsElement
// ref opens it on an axis press before the row is focused, including when the target is on another page.
// Changes: closed, uncontrolled; no handler. Keeps its count, singular/plural text, and 44px phone target.
const files = ["ForecastPlanningGrid.tsx", "Calendar.tsx", "Changes.tsx"];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each(files)("D646: %s has no native details element", (file) => {
  const native = readFileSync(new URL(file, import.meta.url), "utf8").match(/<details\b/u);
  expect(native?.[0], `${file} still renders a native disclosure`).toBeUndefined();
});

function disclosure(name: string, open: boolean) {
  expect(screen.getByText(name, { exact: true })).toBeInTheDocument();
  const [trigger] = screen.queryAllByRole("button", { name });
  if (!trigger) throw new Error(`D646: missing disclosure button named ${name}`);
  expect(trigger).toHaveAttribute("aria-expanded", open ? "true" : "false");
  const id = trigger.getAttribute("aria-controls");
  const panel = id && document.getElementById(id);
  if (!panel) throw new Error(`${name} must control a mounted panel`);
  if (open) expect(panel).not.toHaveAttribute("hidden");
  else expect(panel).toHaveAttribute("hidden", "until-found");
  return { trigger, panel };
}

async function toggle(trigger: HTMLElement, panel: HTMLElement, open: boolean) {
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", open ? "true" : "false");
  await waitFor(() => {
    if (open) expect(panel).not.toHaveAttribute("hidden");
    else expect(panel).toHaveAttribute("hidden", "until-found");
  });
}

it("D646: Forecast retains the recorded drivers in a panel closed by default", async () => {
  render(
    <ForecastPlanningGrid
      document={{
        years: [{ year: 2026, start: "2026-04-01", end: "2027-03-31" }],
        base_drivers: { revenue_growth: { values: ["0.05"], rationale: "Signed contracts" } },
      }}
    />,
  );
  const { trigger, panel } = disclosure("Recorded drivers, rationale and limitations", false);
  const rationale = within(panel).getByText("Signed contracts");
  expect(
    screen.queryByRole("region", { name: "Forecast driver values by planning year" }),
  ).toBeNull();
  await toggle(trigger, panel, true);
  expect(rationale).toBeVisible();
  await toggle(trigger, panel, false);
  expect(rationale).toBeInTheDocument();
});

function drawCalendar(wide: boolean) {
  vi.stubGlobal("matchMedia", (media: string) =>
    Object.assign(new EventTarget(), { media, matches: media === "(min-width: 641px)" && wide }),
  );
  const entry: OutputEntry = {
    selected: true,
    output: {
      module: "CP-2D",
      id: "financing-events",
      label: "Financing calendar",
      href: "",
      sha256: "2".repeat(64),
      events: [{ table: 20, lane: "Financing" }],
    },
    sections: [
      {
        heading: "Events: Financing",
        line: 19,
        level: 3,
        blocks: [
          {
            type: "table",
            line: 20,
            headers: EVENT_HEADERS,
            rows: Array.from({ length: 26 }, (_, index) => {
              const day = String(index + 1).padStart(2, "0");
              return {
                line: 22 + index,
                cells: [
                  `2027-06-${day}`,
                  "day",
                  "2026-09-30",
                  `Financing ${day}`,
                  "Scheduled",
                  "file",
                  "Wall",
                ],
              };
            }),
          },
        ],
      },
    ],
  };
  render(<Calendar calendar={buildCalendar([entry], "current")} />);
}

it.each([false, true])(
  "D646: Calendar starts with the table's wide-query state (%s)",
  async (wide) => {
    drawCalendar(wide);
    const { trigger, panel } = disclosure("Table of events", wide);
    const table = within(panel).getByRole("table", { hidden: true });
    await toggle(trigger, panel, !wide);
    await toggle(trigger, panel, wide);
    if (!wide) await toggle(trigger, panel, true);
    expect(within(panel).getByRole("table", { name: "Published events" })).toBe(table);
  },
);

it.each(["01", "26"])(
  "D646: opening Calendar from a closed table focuses axis event %s",
  async (day) => {
    drawCalendar(false);
    const name = `Financing ${day}`;
    const axis = within(screen.getByTestId("event-axis"));
    const mark = axis.getByRole("button", { name: new RegExp(`^${name},`, "u") });
    const { trigger, panel } = disclosure("Table of events", false);
    fireEvent.click(mark);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const rowHeader = await within(panel).findByRole("rowheader", { name });
    const row = rowHeader.closest("tr");
    await waitFor(() => expect(row).toHaveFocus());
  },
);

const run: PublishedRun = {
  folder: "current",
  issuer: "Sample issuer",
  title: "Full credit assessment",
  period: "FY2026",
  asOf: "2026-03-31",
  pathway: "full",
  modules: {},
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: { hashes: [], instructions: [], calls: [], cap: null },
  },
};
const snapshot: Snapshot = {
  catalogue: { real: [] },
  workspace: { runs: { current: run }, outputs: {}, handoffs: {}, models: [] },
  chips: {},
};

it.each([
  ["Show the 1 measure", ["Interest cover"]],
  ["Show the 2 measures", ["Interest cover", "Net leverage"]],
] as const)(
  "D646: Changes keeps the collapsed count %s and the unmoved measures",
  async (label, measures) => {
    const change: PublishedChanges = {
      pack: {
        measures: measures.map((measure) => ({
          key: measure,
          label: measure,
          prior: { value: "5", unit: "x", period: "FY2025" },
          current: { value: "5", unit: "x", period: "FY2026" },
          difference: 0,
          unit: "x",
        })),
      },
      verdicts: {
        measures: Object.fromEntries(
          measures.map((measure) => [measure, { kind: "comparable", label: "Same definition" }]),
        ),
      },
    };
    render(<ReportChanges snapshot={snapshot} run={run} entries={[]} change={change} />);
    const { trigger, panel } = disclosure(label, false);
    expect(screen.getByText("No comparable measure moved between the two runs.")).toBeVisible();
    await toggle(trigger, panel, true);
    for (const measure of measures) expect(within(panel).getByText(measure)).toBeVisible();
    await toggle(trigger, panel, false);
  },
);
