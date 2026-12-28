import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HEADERS = [
  "Event date",
  "Date precision",
  "Published",
  "Event",
  "Status",
  "Source",
  "Credit relevance",
];
const SIGNATURE = [
  "2027-03-15",
  "day",
  "2026-09-30",
  "10-K filing signature",
  "Historical",
  "f.pdf",
  "Administrative filing",
];

function runFor(folder: string) {
  const id = `${folder}/outputs/CP-1.md`;
  const run = {
    folder,
    issuer: folder,
    asOf: "2026-11-16",
    period: "FY2026",
    pathway: "credit_snapshot",
    modules: { "CP-1": { outputs: [id], default: id } },
    changes: { first_run: true },
    evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [], zip: null },
  } as unknown as PublishedRun;
  const output = {
    id,
    run: `${folder}Key`,
    module: "CP-1",
    label: "Financial foundation",
    href: id,
    sha256: `digest-${folder}`,
    events: [{ lane: "Dated events", table: 42 }],
    state: { established: true, declared: null },
  };
  const handoff = [
    {
      heading: "Events",
      level: 2,
      line: 40,
      blocks: [
        { type: "table", line: 42, headers: HEADERS, rows: [{ line: 44, cells: SIGNATURE }] },
      ],
    },
  ];
  return { run, id, output, handoff };
}

function snapshotOf(folders: string[]) {
  const parts = folders.map(runFor);
  return {
    catalogue: {
      real: folders.map((f) => ({
        id: f,
        name: f,
        issuer: f,
        title: "",
        date: "",
        period: "FY2026",
        sector: "",
        metrics: {},
      })),
    },
    workspace: {
      runs: Object.fromEntries(parts.map((p) => [`${p.run.folder}Key`, p.run])),
      outputs: Object.fromEntries(parts.map((p) => [p.id, p.output])),
      handoffs: Object.fromEntries(parts.map((p) => [p.output.sha256, p.handoff])),
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

const filter = () => screen.getByRole("checkbox", { name: "Hide routine filing signatures" });

async function open(id: string) {
  window.history.replaceState(null, "", "/#calendar");
  const view = render(<ReportReader id={id} mode="synthetic" />);
  await screen.findByRole("checkbox", { name: "Hide routine filing signatures" });
  return view;
}

it("hides routine filing signatures by default, holds changes across tabs while one report is open, and resets when closed or switched (E-RP-03)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(snapshotOf(["acme", "beta"])))),
  );
  const view = await open("acme");
  expect(filter()).toBeChecked();
  expect(screen.queryByRole("rowheader", { name: "10-K filing signature" })).toBeNull();
  fireEvent.click(filter());
  expect(filter()).not.toBeChecked();
  expect(screen.getByRole("rowheader", { name: "10-K filing signature" })).toBeInTheDocument();
  act(() => {
    window.location.hash = "#overview";
  });
  await vi.waitFor(() => {
    expect(screen.queryByRole("checkbox", { name: "Hide routine filing signatures" })).toBeNull();
  });
  act(() => {
    window.location.hash = "#calendar";
  });
  expect(
    await screen.findByRole("checkbox", { name: "Hide routine filing signatures" }),
  ).not.toBeChecked();
  view.unmount();
  const reopened = await open("acme");
  expect(filter()).toBeChecked();
  reopened.unmount();
  const second = await open("acme");
  expect(filter()).toBeChecked();
  fireEvent.click(filter());
  expect(filter()).not.toBeChecked();
  second.rerender(<ReportReader id="beta" mode="synthetic" />);
  await vi.waitFor(() => {
    expect(filter()).toBeChecked();
  });
  second.rerender(<ReportReader id="acme" mode="synthetic" />);
  await vi.waitFor(() => {
    expect(filter()).toBeChecked();
  });
});
