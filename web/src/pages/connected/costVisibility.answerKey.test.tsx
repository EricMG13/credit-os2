import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectedRun as Run } from "./api";
import { CostVisibility } from "./costVisibility";
import type { PublishedRun } from "./publishedReport";
import { ReportRecord } from "./report/Record";
import { RunProgress } from "./RunProgress";

// AK-C16 (spec 2026-12-07-last-items, 6.4): a non-admin's run page and report record draw no
// spend block and no "Cap usage" item, decided by the account's role and not by a missing field.

const RUN_ID = "20261124-210000-01";
const FIGURES = [
  "Spend against the cap",
  "Cap usage is unavailable",
  "Cap is unavailable",
  "Recorded cap",
  "Cap usage",
  "8.38",
  "7.31",
  "1.07",
];

const spendRun = {
  id: RUN_ID,
  status: "running",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["Report", "waiting"],
  ],
  cap: "30",
  spent: "8.38",
  settled_spent: "7.31",
  held: "1.07",
  started_at: "2026-11-24T21:00:00Z",
  observed_at: "2026-11-24T21:05:00Z",
  events: [],
};
const record: Run = {
  id: "case",
  issuer_name: "Issuer",
  as_of: "2026-11-17",
  pathway: "credit_snapshot",
  status: "finished",
  reason: "",
  modules: [],
  observed_at: "2026-11-17T12:00:00Z",
  execution: "live-provider",
  cap: "30",
  spent: "8.38",
  settled_spent: "7.31",
  held: "1.07",
  events: [],
};
const published = {
  folder: "case",
  issuer: "Issuer",
  title: "Issuer credit view",
  period: "2026",
  asOf: "2026-11-17",
  pathway: "credit_snapshot",
  modules: {},
  record: { steps: [] },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    downloads: [],
    zip: null,
    record: { hashes: [], instructions: [], calls: [], cap: "30" },
  },
} as unknown as PublishedRun;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stub(body: unknown) {
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(body)));
}

function runPage(show: boolean) {
  return render(
    <CostVisibility.Provider value={show}>
      <RunProgress id={RUN_ID} mode="live" />
    </CostVisibility.Provider>,
  );
}

it("a non-admin's run page draws no spend block even when the reply still carries the figures", async () => {
  stub(spendRun);
  const { container } = runPage(false);
  await screen.findByText("Module pipeline");
  for (const text of FIGURES) expect(container.textContent).not.toContain(text);
});

it("a non-admin's run page draws none when the figures are absent, and no note about them", async () => {
  stub(
    Object.fromEntries(
      Object.entries(spendRun).filter(
        ([key]) => !["cap", "spent", "settled_spent", "held"].includes(key),
      ),
    ),
  );
  const { container } = runPage(false);
  await screen.findByText("Module pipeline");
  for (const text of FIGURES) expect(container.textContent).not.toContain(text);
});

it("an Admin's run page draws the spend block as on main, and the note when spent is null", async () => {
  stub(spendRun);
  const first = runPage(true);
  expect(await screen.findByText("Spend against the cap")).toBeVisible();
  expect(first.container.textContent).toContain("8.38");
  cleanup();
  stub({ ...spendRun, spent: null });
  runPage(true);
  expect(
    await screen.findByText("Cap usage is unavailable; the budget journal could not be read"),
  ).toBeVisible();
});

it("a non-admin's report record has no Cap usage item; an Admin's keeps it", async () => {
  stub(record);
  const hidden = render(
    <CostVisibility.Provider value={false}>
      <ReportRecord run={published} entries={[]} mode="live" />
    </CostVisibility.Provider>,
  );
  await screen.findByText("Elapsed");
  for (const text of FIGURES) expect(hidden.container.textContent).not.toContain(text);
  cleanup();
  stub(record);
  render(
    <CostVisibility.Provider value={true}>
      <ReportRecord run={published} entries={[]} mode="live" />
    </CostVisibility.Provider>,
  );
  expect(await screen.findByText("Cap usage")).toBeVisible();
});

it("a non-admin's resume sheet draws no cap or hold and posts without X-Shown-Cap", async () => {
  let postHeaders: Headers | undefined;
  const preview = {
    run_id: RUN_ID,
    issuer_id: "northbridge",
    issuer_name: "Northbridge",
    as_of: "2025-03-31",
    pathway: "credit_snapshot",
    model: "gpt-5.4",
    effort: "medium",
    status: "failed",
    reason: "",
    accepted_modules: ["CP-0"],
    remaining_modules: ["CP-1"],
    ordered_modules: ["CP-0", "CP-1"],
    estimate_note: "",
    prior: null,
    prior_choice: "auto",
    web_lookup: true,
    web_search: true,
    actor_locked: true,
    submitted_by: "Eric G",
    digest: "sha256:abc",
  };
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (url.endsWith("/resume") && init?.method === "POST") {
      postHeaders = new Headers(init.headers);
      return Promise.resolve(
        Response.json({ run: "n", status: "queued", resumed_from: RUN_ID, retained_modules: [] }),
      );
    }
    if (url.endsWith("/resume")) return Promise.resolve(Response.json(preview));
    return Promise.resolve(
      Response.json({
        ...spendRun,
        status: "failed",
        reason: "Draft rejected.",
        stopped_by: "checker",
        resumable: true,
        ended_at: "2026-11-24T21:09:00Z",
      }),
    );
  });
  const onNavigate = vi.fn();
  render(
    <CostVisibility.Provider value={false}>
      <RunProgress id={RUN_ID} mode="live" onNavigate={onNavigate} />
    </CostVisibility.Provider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));
  const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
  await within(dialog).findByRole("checkbox");
  for (const text of ["Fresh spending cap", "Single-call hold", "Estimated remaining"])
    expect(dialog.textContent).not.toContain(text);
  fireEvent.click(within(dialog).getByRole("checkbox"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Approve and resume run" }));
  await waitFor(() => {
    expect(onNavigate).toHaveBeenCalledWith("/run/n");
  });
  expect(postHeaders?.has("X-Shown-Cap")).toBe(false);
});

// Round 1 (mx-adversary F1, F2): the record's per-call "Settled USD" column and the resume sheet's
// "USD 0.00" skip title are money figures too.
const callsRun = {
  ...published,
  evidence: {
    ...published.evidence,
    record: {
      ...published.evidence.record,
      calls: [
        {
          module: "CP-1",
          attempt: 1,
          started: "2026-11-17T10:00:00Z",
          http_status: 200,
          error_class: null,
          settled_usd: "7.31",
        },
      ],
    },
  },
} as unknown as PublishedRun;

it("a non-admin's report record draws no per-call settled USD column; an Admin's keeps it", async () => {
  stub(record);
  const hidden = render(
    <CostVisibility.Provider value={false}>
      <ReportRecord run={callsRun} entries={[]} mode="live" />
    </CostVisibility.Provider>,
  );
  await screen.findByText("Elapsed");
  expect(hidden.container.textContent).toContain("Attempt");
  for (const text of ["7.31", "1.07", "8.38", "USD", "Settled USD"])
    expect(hidden.container.textContent).not.toContain(text);
  cleanup();
  stub(record);
  const shown = render(
    <CostVisibility.Provider value={true}>
      <ReportRecord run={callsRun} entries={[]} mode="live" />
    </CostVisibility.Provider>,
  );
  await screen.findByText("Elapsed");
  expect(shown.container.textContent).toContain("Settled USD");
  expect(shown.container.textContent).toContain("7.31");
});

async function resumeDialog(show: boolean) {
  const preview = {
    run_id: RUN_ID,
    issuer_id: "northbridge",
    issuer_name: "Northbridge",
    as_of: "2025-03-31",
    pathway: "credit_snapshot",
    model: "gpt-5.4",
    effort: "medium",
    status: "failed",
    reason: "",
    accepted_modules: ["CP-0"],
    remaining_modules: ["CP-1"],
    ordered_modules: ["CP-0", "CP-1"],
    estimate_note: "",
    prior: null,
    prior_choice: "auto",
    web_lookup: true,
    web_search: true,
    actor_locked: true,
    submitted_by: "Eric G",
    digest: "sha256:abc",
  };
  vi.stubGlobal("fetch", (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (url.endsWith("/resume")) return Promise.resolve(Response.json(preview));
    return Promise.resolve(
      Response.json({
        ...spendRun,
        status: "failed",
        reason: "Draft rejected.",
        stopped_by: "checker",
        resumable: true,
        ended_at: "2026-11-24T21:09:00Z",
      }),
    );
  });
  render(
    <CostVisibility.Provider value={show}>
      <RunProgress id={RUN_ID} mode="live" />
    </CostVisibility.Provider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));
  const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
  await within(dialog).findByRole("checkbox");
  return dialog;
}

it("the resume sheet's skipped-modules title states USD 0.00 for an Admin only", async () => {
  const hidden = await resumeDialog(false);
  expect(hidden.textContent).toContain("Skipped (already accepted)");
  expect(hidden.textContent).not.toContain("USD");
  cleanup();
  const shown = await resumeDialog(true);
  expect(shown.textContent).toContain("Skipped (already accepted, USD 0.00)");
});

it("a page rendered without a provider fails closed", async () => {
  stub(spendRun);
  const { container } = render(<RunProgress id={RUN_ID} mode="live" />);
  await screen.findByText("Module pipeline");
  for (const text of FIGURES) expect(container.textContent).not.toContain(text);
});
