import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ModelMode from "../../iq/modes/ModelMode";
import type { WorkspaceFlagsReply } from "../../iq/selectionTypes";
import type { PublishedRun } from "../publishedReport";
import { Forecast } from "../report/Forecast";
import { entry } from "../report/fixtures/chartEntry";
import type { ReportView } from "../reportView";
import {
  clearDeclinedTransfer,
  isDeclinedTransfer,
  loadPendingTransfer,
  saveDeclinedTransfer,
  savePendingTransfer,
  type ScenarioCheckpoint,
  type ScenarioReceipt,
} from "./scenarioApi";
import { useForecastSandbox } from "./useForecastSandbox";

const COLLECTION = "/connected/iq/scenarios/checkpoints";
const SNAPSHOTS = "/connected/deliverables/snapshot";
const RUN = "synthetic-ae7";
const CONTEXT = `/connected/iq/scenarios/context?run_folder=${RUN}`;
const CHECKPOINT_ID = "a".repeat(32);
const BL1 = { runFolder: RUN, edition: 1, runDigest: "1".repeat(64) };
const BL2 = { runFolder: RUN, edition: 2, runDigest: "2".repeat(64) };
const SOURCE = { id: "SNAP-1", version: 3, runDigest: BL1.runDigest };
const COMMITTED_ID = "c".repeat(32);
const OPERATION = {
  checkpointId: CHECKPOINT_ID,
  operationId: "operation-1",
  sourceSnapshotRevisionId: SOURCE.id,
  expectedSnapshotVersion: SOURCE.version,
};
const CAPEX = [
  { date: "2027-06-30", amount: "10", unit: "USD millions" },
  { date: "2027-09-01", amount: "10", unit: "USD millions" },
];
const SCHEDULE = {
  currency: "USD",
  unit: "millions",
  opening_cash: "120",
  revolver_available: "50",
  revolver_rate: "0.06",
  minimum_cash: "30",
  quarterly_fcf: [
    { date: "2027-03-31", amount: "15" },
    { date: "2027-06-30", amount: "10" },
    { date: "2027-09-30", amount: "5" },
  ],
  maturities: [{ date: "2027-09-15", amount: "150", label: "Maturity" }],
  dated_capex: [],
  undated_receipts: [],
};
const TROUGH = {
  eventDate: "2027-09-15",
  cashBeforeDraw: "-25.0000",
  drawAmount: "55.0000",
  projectedAvailableLiquidity: "-5.0000",
  shortfallAmount: "5.0000",
  breachesMinimum: true,
};
const CHECKPOINT: ScenarioCheckpoint = {
  id: CHECKPOINT_ID,
  revision: 1,
  title: "Northbridge scenario checkpoint",
  issuerId: "northbridge-internal-id",
  issuerName: "Northbridge Credit",
  baseline: BL1,
  assumptions: { dated_capex: CAPEX },
  datedLiquidity: {
    currency: "USD",
    unit: "millions",
    periods: [{ periodEndDate: "2027-06-30", endingCash: "135.0000" }],
    events: [TROUGH],
    undatedReceipts: [],
    timingStatus: "dated",
    revolverAvailabilityStatus: "known",
    disclosures: [],
    firstBreachDate: "2027-09-15",
    shortfallAmount: "5.0000",
    datedMinimum: TROUGH,
  },
};
const OLDER_CHECKPOINT = {
  ...CHECKPOINT,
  id: "b".repeat(32),
  title: "Northbridge downside checkpoint",
};
const RUN_VIEW: ReportView = {
  folder: RUN,
  entries: [],
  models: [],
  modules: [],
  lead: undefined,
  catalogue: undefined,
};
const WORKSPACE: WorkspaceFlagsReply = {
  workspacePreview: false,
  previewSendEnabled: false,
  selectionWritesEnabled: false,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [
    {
      id: "alternative",
      label: "Alternative",
      vendor: "Unapproved",
      route: "Unavailable",
      disabledReason: "Admin approval required",
    },
  ],
};

function mountForecast(view = RUN_VIEW, deliveryDigest?: string | null) {
  const run = {
    folder: RUN,
    issuer: "Northbridge",
    publicationVerified: true,
    ...(deliveryDigest === undefined ? {} : { deliveryDigest }),
  } as PublishedRun;
  return render(<Forecast view={view} run={run} />);
}

async function enterSandbox() {
  fireEvent.click(await screen.findByRole("button", { name: "Analyst Sandbox (Editable)" }));
}

function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

function receipt(operationId: string, baseline = BL1): ScenarioReceipt {
  return {
    checkpointId: CHECKPOINT_ID,
    checkpointRevision: 1,
    operationId,
    baseline,
    assumptions: CHECKPOINT.assumptions,
    datedMinimum: TROUGH,
  };
}

function committed(operationId: string, baseline = BL1) {
  return {
    status: "transferred" as const,
    operationId,
    sourceSnapshotRevisionId: SOURCE.id,
    expectedSnapshotVersion: SOURCE.version,
    committedSnapshotRevisionId: COMMITTED_ID,
    committedSnapshotVersion: 4,
    receipt: receipt(operationId, baseline),
  };
}

function mockServer({
  initial = [],
  schedule = SCHEDULE,
  transfers = [],
  writableSnapshot = SOURCE,
  context,
  save,
  readCheckpoint,
  push,
  read,
}: {
  initial?: ScenarioCheckpoint[];
  schedule?: Omit<typeof SCHEDULE, "maturities" | "revolver_available"> & {
    maturities: { date: string | null; amount: string; label: string }[];
    revolver_available: string | null;
  };
  transfers?: NonNullable<ScenarioCheckpoint["transfers"]>;
  writableSnapshot?: typeof SOURCE | null;
  context?: () => Response;
  save?: () => ScenarioCheckpoint;
  readCheckpoint?: (id: string) => Response;
  push?: (body: Record<string, unknown>) => Response | Promise<Response>;
  read?: () => Promise<Response>;
} = {}) {
  const writes: Record<string, unknown>[] = [];
  const saves: Record<string, unknown>[] = [];
  const paths: string[] = [];
  let marker: ScenarioReceipt | undefined;
  const fetchMock = vi.fn((path: string, init?: RequestInit) => {
    paths.push(path);
    const method = init?.method ?? "GET";
    if (init?.method === "POST") expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("csrf");
    const body =
      typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : {};
    if (path === CONTEXT) {
      if (context) return Promise.resolve(context());
      return Promise.resolve(
        Response.json({
          baseline: BL1,
          datedLiquidityInput: schedule,
          writableSnapshot,
          checkpoints: initial,
        }),
      );
    }
    if (path === SNAPSHOTS) {
      return Promise.resolve(Response.json({}, { headers: { "X-CSRF-Token": "csrf" } }));
    }
    if (path === COLLECTION && method === "POST") {
      saves.push(body);
      return Promise.resolve(Response.json(save?.() ?? CHECKPOINT, { status: 201 }));
    }
    if (path === COLLECTION) return Promise.resolve(Response.json({ checkpoints: initial }));
    if (method === "GET" && readCheckpoint && path.startsWith(`${COLLECTION}/`)) {
      const id = decodeURIComponent(path.slice(COLLECTION.length + 1));
      return Promise.resolve(readCheckpoint(id));
    }
    if (path === `${COLLECTION}/${CHECKPOINT_ID}`) {
      return Promise.resolve(Response.json({ ...CHECKPOINT, transfers }));
    }
    if (path === `${COLLECTION}/${CHECKPOINT_ID}/transfer`) {
      writes.push(body);
      if (push) return Promise.resolve(push(body));
      const result = committed(String(body.operation_id));
      marker = result.receipt;
      return Promise.resolve(Response.json(result));
    }
    if (path === `${SNAPSHOTS}/${COMMITTED_ID}`) {
      if (read) return read();
      const committedReceipt = marker ?? receipt(OPERATION.operationId);
      return Promise.resolve(snapshotReply(committedReceipt));
    }
    throw new Error(`Unexpected request ${method} ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { paths, writes, saves };
}

function snapshotReply(marker: ScenarioReceipt, state = "draft") {
  return Response.json({
    id: COMMITTED_ID,
    version: 4,
    state,
    run_digest: marker.baseline.runDigest,
    analyst_state: { scenarioTransfer: marker },
  });
}

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  localStorage.clear();
  window.history.replaceState({}, "", "/");
  vi.unstubAllGlobals();
});

it("EX-K4-12..16 and EX-K4-18 saves an immutable checkpoint with explicit units and exact working-copy undo", async () => {
  const { saves } = mockServer();
  mountForecast();
  await enterSandbox();
  const dated = within(screen.getByRole("region", { name: "Dated liquidity" }));
  const june = dated.getByRole("row", { name: /2027-06-30/ });
  expect(
    within(june)
      .getAllByRole("cell")
      .map((cell) => cell.textContent),
  ).toEqual(["145.0000", "145.0000", "0.0000"]);
  const date = dated.getByLabelText("Capex date");
  const amount = dated.getByLabelText("Capex amount");
  const unit = dated.getByRole("combobox", { name: "Capex unit" });
  expect(date).toHaveClass("h-9");
  expect(amount).toHaveClass("h-9");
  expect(unit).toHaveClass("h-9");
  fireEvent.change(date, { target: { value: "2027-06-30" } });
  fireEvent.change(amount, { target: { value: "10" } });
  click("Add dated capex");
  expect(screen.getByText("Dated capex requires a unit.")).toBeVisible();
  expect(june).toHaveTextContent("145.0000");
  fireEvent.change(unit, { target: { value: "USD millions" } });
  click("Add dated capex");
  fireEvent.change(date, { target: { value: "2027-09-01" } });
  fireEvent.change(amount, { target: { value: "10" } });
  fireEvent.change(unit, { target: { value: "USD millions" } });
  click("Add dated capex");
  expect(june).toHaveTextContent("135.0000");
  expect(dated.getByText("First shortfall · 2027-09-15")).toBeVisible();
  expect(dated.getByText("First shortfall · 2027-09-15")).toHaveClass("tabular-nums");
  expect(dated.getByText("Dated trough · 2027-09-15")).toHaveClass("tabular-nums");
  for (const name of ["Edit capex on 2027-06-30", "Remove capex on 2027-06-30"]) {
    expect(dated.getByRole("button", { name })).toHaveClass(
      "bg-primary",
      "before:border-border-control",
    );
  }
  expect(dated.getByText("55.0000")).toBeVisible();
  expect(dated.getByText("-25.0000")).toBeVisible();
  expect(dated.getByText("-5.0000")).toBeVisible();
  expect(dated.getByText("5.0000")).toBeVisible();

  const save = await screen.findByRole("button", { name: "Save checkpoint" });
  fireEvent.click(save);
  fireEvent.click(save);
  await screen.findByText("Northbridge scenario checkpoint · Revision 1");
  expect(screen.getByText("Saved to checkpoint")).toBeVisible();
  expect(saves).toHaveLength(1);
  expect(saves[0]).toMatchObject({
    run_folder: RUN,
    edition: 1,
    run_digest: BL1.runDigest,
    dated_capex: CAPEX,
  });
  expect(saves[0]?.operation_id).toEqual(expect.any(String));
  click("Undo");
  expect(screen.getByText("Unsaved sandbox edits")).toBeVisible();
  expect(dated.queryByText("First shortfall · 2027-09-15")).toBeNull();
  expect(dated.getByText("2027-06-30 · 10 USD millions")).toBeVisible();
  expect(dated.queryByText("2027-09-01 · 10 USD millions")).toBeNull();
  click("Reset to Baseline");
  click("Confirm reset");
  expect(
    within(june)
      .getAllByRole("cell")
      .map((cell) => cell.textContent),
  ).toEqual(["145.0000", "145.0000", "0.0000"]);
  expect(screen.getByText("Northbridge scenario checkpoint · Revision 1")).toBeVisible();
  expect(saves).toHaveLength(1);
});

function annualForecastView(split = false): ReportView {
  const handoff = entry("CP-2G", "Forward credit model");
  const cashflow = { ...annualCashflow(split), units: "USD millions", limits: [] };
  return {
    ...RUN_VIEW,
    entries: [handoff],
    models: [
      {
        id: "model",
        issuerKey: "northbridge",
        runId: RUN,
        runFolder: RUN,
        href: "",
        download: "",
        sources: [{ role: "forecast", output: handoff.output.id, sha256: handoff.output.sha256 }],
        cashflow,
      },
    ],
  };
}

it("EX-K4-14 undoes one driver edit after consecutive keystrokes", async () => {
  mockServer();
  mountForecast(annualForecastView());
  await enterSandbox();
  const driver = screen.getByRole("spinbutton", { name: "Tax & working capital (pp)" });
  expect(screen.getByText("Combined cash taxes and working capital (legacy run)")).toBeVisible();
  fireEvent.change(driver, { target: { value: "1" } });
  fireEvent.change(driver, { target: { value: "12" } });
  expect(driver).toHaveValue(12);
  click("Undo");
  expect(driver).toHaveValue(0);
  expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();

  const margin = screen.getByRole("spinbutton", { name: "EBITDA margin (pp)" });
  fireEvent.change(driver, { target: { value: "1" } });
  fireEvent.change(margin, { target: { value: "2" } });
  click("Undo");
  expect(margin).toHaveValue(0);
  expect(driver).toHaveValue(1);
});

it("warns when scenario context fails in the default baseline view without a model", async () => {
  mockServer({ context: () => Response.json({}, { status: 503 }) });
  mountForecast();
  expect(await screen.findByText(/Dated liquidity context is unavailable/)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Scenario checkpoint" })).toBeNull();
});

it("EX-K4-06 discloses missing timing without a no-shortfall claim", async () => {
  mockServer({
    schedule: { ...SCHEDULE, maturities: [{ date: null, amount: "150", label: "Q3 2027" }] },
  });
  mountForecast();
  const card = within(await screen.findByRole("region", { name: "Dated liquidity" }));
  expect(card.getByText(/Timing is missing/)).toBeVisible();
  expect(card.queryByText(/no shortfall|dated trough/i)).toBeNull();
});

it("EX-K4-08 shows the required draw with missing revolver availability", async () => {
  mockServer({ schedule: { ...SCHEDULE, revolver_available: null } });
  mountForecast();
  const card = within(await screen.findByRole("region", { name: "Dated liquidity" }));
  expect(card.getByText("Revolver availability is missing.")).toBeVisible();
  expect(card.getByText("35.0000")).toBeVisible();
  expect(card.queryByText(/first shortfall|no shortfall/i)).toBeNull();
});

function annualCashflow(split: boolean) {
  const figures = [
    ["Revenue", "110"],
    ["EBITDA (as named in Financial foundation)", "22"],
    ["Cash taxes and working capital, combined", "22"],
    ...(split
      ? [
          ["Cash tax", "33"],
          ["Working capital", "-11"],
        ]
      : []),
  ];
  return {
    columns: [{ label: "FY2027E", group: "Base case" }],
    rows: figures.map(([label, exact]) => ({
      label,
      cells: [{ status: "value", exact, display: exact }],
    })),
  };
}

it.each([true, false])("EX-K4-09..11 and EX-K4-18 use recorded tax/WC basis, split=%s", (split) => {
  const { result } = renderHook(() =>
    useForecastSandbox(annualCashflow(split), undefined, "USD millions"),
  );
  act(() => {
    result.current.setMode("sandbox");
  });
  const rows = result.current.comparison?.filter(({ label }) => /tax|capital/i.test(label));
  expect(rows?.map(({ label, exact }) => [label, exact])).toEqual(
    split
      ? [
          ["Cash tax", "33"],
          ["Working capital", "-11"],
        ]
      : [["Cash taxes and working capital", "22"]],
  );
  const driver = split ? "cashTaxPct" : "taxWcPp";
  act(() => {
    result.current.setDelta(driver, 2, "");
  });
  expect(result.current.unitError).toContain("requires a unit");
  expect(result.current.deltas[driver]).toBe(0);
  act(() => {
    result.current.setDelta(driver, 2, "pp");
  });
  expect(result.current.deltas[driver]).toBe(2);
  act(() => {
    result.current.undo();
  });
  expect(result.current.deltas[driver]).toBe(0);
});

it("EX-K4-19..21 waits for published returned-ID read-back before showing a receipt", async () => {
  let release: ((response: Response) => void) | undefined;
  const server = mockServer({
    initial: [CHECKPOINT],
    read: () =>
      new Promise<Response>((resolve) => {
        release = resolve;
      }),
  });
  mountForecast();
  await enterSandbox();
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  await waitFor(() => {
    expect(server.paths).toContain(`${SNAPSHOTS}/${COMMITTED_ID}`);
  });
  expect(server.paths).not.toContain(`${SNAPSHOTS}/${SOURCE.id}`);
  expect(screen.queryByText("Saved to Snapshot")).toBeNull();
  const operationId = String(server.writes[0]?.operation_id);
  release?.(snapshotReply(receipt(operationId), "published"));
  expect(await screen.findByText("Saved to Snapshot")).toBeVisible();
  expect(screen.getByText("Baseline · Edition 1")).toBeVisible();
  expect(screen.getByText("2027-09-01 · 10 USD millions")).toBeVisible();
  for (const identifier of [CHECKPOINT_ID, COMMITTED_ID, RUN, BL1.runDigest]) {
    const traceField = screen.getByText(identifier);
    expect(traceField).not.toBeVisible();
    expect(traceField.closest("details")).toHaveTextContent("Transfer trace");
  }
  expect(loadPendingTransfer(RUN)).toBeNull();
});

it("rejects a committed revision that points to a different checkpoint", async () => {
  mockServer({
    initial: [CHECKPOINT],
    read: () =>
      Promise.resolve(
        snapshotReply({
          ...receipt(OPERATION.operationId),
          checkpointId: "b".repeat(32),
        }),
      ),
  });
  mountForecast();
  await enterSandbox();
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  expect(await screen.findByText("The Snapshot revision could not be verified.")).toBeVisible();
  expect(screen.queryByText("Saved to Snapshot")).toBeNull();
  expect(screen.queryByText("Only the checkpoint is saved.")).toBeNull();
});

it("shows a verification message when the Snapshot response lacks analyst state", async () => {
  const transfers = [committed(OPERATION.operationId)];
  mockServer({
    initial: [{ ...CHECKPOINT, transfers }],
    transfers,
    read: () => Promise.resolve(Response.json({ id: COMMITTED_ID, state: "published" })),
  });
  mountForecast();
  expect(await screen.findByText("The Snapshot revision could not be verified.")).toBeVisible();
  expect(screen.queryByText("Saved to Snapshot")).toBeNull();
});

it.each([1, 2])(
  "EX-K4-17 requires acceptance of the recalculated baseline; edition=%s",
  async (edition) => {
    const rebased = { ...BL2, edition };
    let operationId = "";
    const server = mockServer({
      initial: [CHECKPOINT],
      push: (body) => {
        operationId = String(body.operation_id);
        if (body.accepted_rebase_digest === BL2.runDigest) {
          return Response.json(committed(operationId, rebased));
        }
        return Response.json(
          {
            error: "baseline_changed",
            checkpointBaseline: BL1,
            currentBaseline: rebased,
            rebasedComparison: {
              datedLiquidity: CHECKPOINT.datedLiquidity,
              outputs: {
                annualComparisonUnavailable:
                  "The admitted dated schedule supplies no annual inputs.",
                datedCashComparison: [
                  {
                    periodEndDate: "2027-06-30",
                    baseline: "145.0000",
                    scenario: "135.0000",
                    difference: "-10.0000",
                  },
                ],
              },
            },
          },
          { status: 409 },
        );
      },
      read: () => Promise.resolve(snapshotReply(receipt(operationId, rebased))),
    });
    mountForecast();
    await enterSandbox();
    fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
    const accept = await screen.findByRole("button", { name: "Accept rebased comparison" });
    expect(server.writes).toHaveLength(1);
    const notice =
      edition === 1
        ? "Edition 1 has a new published baseline."
        : "The published baseline changed from edition 1 to edition 2.";
    expect(screen.getByText(notice)).toBeVisible();
    expect(screen.getByText(/Annual scenario outputs could not be recalculated/)).toBeVisible();
    expect(screen.queryByText("Saved to Snapshot")).toBeNull();
    fireEvent.click(accept);
    expect(await screen.findByText("Saved to Snapshot")).toBeVisible();
    expect(server.writes[1]).toMatchObject({
      operation_id: server.writes[0]?.operation_id,
      accepted_rebase_edition: edition,
      accepted_rebase_digest: BL2.runDigest,
    });
    expect(screen.getByText(`Baseline · Edition ${String(edition)}`)).toBeVisible();
  },
);

it("discloses a blocked rebase and refuses stale annual drivers after decline", async () => {
  let baseline = BL1;
  const { writes, saves } = mockServer({
    initial: [CHECKPOINT],
    context: () =>
      Response.json({
        baseline,
        datedLiquidityInput: baseline === BL1 ? SCHEDULE : null,
        writableSnapshot: SOURCE,
        checkpoints: [CHECKPOINT],
      }),
    push: () => {
      baseline = BL2;
      return Response.json(
        {
          error: "baseline_changed",
          checkpointBaseline: BL1,
          currentBaseline: BL2,
          rebasedComparison: {
            blocked: "dated_liquidity_unavailable",
            annualComparisonUnavailable: true,
            datedLiquidity: null,
            outputs: { datedCashComparison: [] },
          },
        },
        { status: 409 },
      );
    },
  });
  mountForecast(annualForecastView());
  await enterSandbox();
  const driver = screen.getByRole("spinbutton", { name: "Tax & working capital (pp)" });
  fireEvent.change(driver, { target: { value: "5" } });
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  expect(await screen.findByText("The new baseline has no dated liquidity inputs.")).toBeVisible();
  expect(screen.getByText(/Annual scenario outputs could not be recalculated/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Accept rebased comparison" })).toBeNull();
  const save = screen.getByRole("button", { name: "Save checkpoint" });
  await waitFor(() => expect(save).toBeEnabled());
  click("Decline rebase");
  expect(screen.queryByRole("button", { name: "Decline rebase" })).toBeNull();
  expect(loadPendingTransfer(RUN)).toBeNull();
  expect(driver).toHaveValue(5);
  click("Save checkpoint");
  expect(saves).toEqual([]);
  expect(
    screen.getByText(
      "The report baseline changed since this page loaded. Reload the report to recalculate annual drivers against the latest baseline before saving.",
    ),
  ).toBeVisible();
  expect(writes).toHaveLength(1);
});

it.each([true, false])(
  "saves dated capex without stale annual outputs after declining a rebase, split=%s",
  async (split) => {
    const rebased = { ...BL2, edition: split ? BL1.edition : BL2.edition };
    let baseline = BL1;
    const { saves } = mockServer({
      initial: [CHECKPOINT],
      context: () =>
        Response.json({
          baseline,
          datedLiquidityInput: SCHEDULE,
          writableSnapshot: SOURCE,
          checkpoints: [CHECKPOINT],
        }),
      push: () => {
        baseline = rebased;
        return Response.json(
          {
            error: "baseline_changed",
            checkpointBaseline: BL1,
            currentBaseline: rebased,
            rebasedComparison: {
              annualComparisonUnavailable: true,
              datedLiquidity: CHECKPOINT.datedLiquidity,
              outputs: { datedCashComparison: [] },
            },
          },
          { status: 409 },
        );
      },
    });
    mountForecast(annualForecastView(split));
    await enterSandbox();
    fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
    const decline = await screen.findByRole("button", { name: "Decline rebase" });
    await waitFor(() => expect(decline).toBeEnabled());
    fireEvent.click(decline);
    const dated = within(screen.getByRole("region", { name: "Dated liquidity" }));
    fireEvent.change(dated.getByLabelText("Capex date"), { target: { value: "2027-06-30" } });
    fireEvent.change(dated.getByLabelText("Capex amount"), { target: { value: "10" } });
    fireEvent.change(dated.getByRole("combobox", { name: "Capex unit" }), {
      target: { value: "USD millions" },
    });
    click("Add dated capex");
    click("Save checkpoint");
    expect(saves).toHaveLength(1);
    expect(saves[0]).toMatchObject({
      run_folder: RUN,
      edition: rebased.edition,
      run_digest: BL2.runDigest,
      dated_capex: CAPEX.slice(0, 1),
      driver_deltas: [],
      tax_wc_mode: split ? "separate" : "combined",
    });
    expect(saves[0]?.outputs).toEqual({
      ...(split ? { cash_tax: null, working_capital: null } : { tax_wc: null }),
      annualComparison: [],
      annualComparisonUnavailable: true,
    });
    expect(dated.getByText(/annual figures are omitted/i)).toBeVisible();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Save checkpoint" })).toBeEnabled();
    });
  },
);

const ANNUAL_OMISSION = /Annual figures are omitted from new checkpoints/;

it("warns of mixed baselines in the default Published Baseline mode", async () => {
  mockServer({
    context: () =>
      Response.json({
        baseline: BL2,
        datedLiquidityInput: SCHEDULE,
        writableSnapshot: SOURCE,
        checkpoints: [],
      }),
  });
  mountForecast(annualForecastView(), BL1.runDigest);
  const dated = within(await screen.findByRole("region", { name: "Dated liquidity" }));
  expect(dated.getByRole("columnheader", { name: "Published baseline" })).toBeVisible();
  const notice = dated.getByRole("status");
  expect(notice).toHaveTextContent(/latest admitted baseline.*earlier annual baseline.*reload/i);
  for (const metric of [
    dated.getByText("Dated trough · 2027-09-15"),
    dated.getByRole("table", { name: "Quarter-end cash" }),
  ]) {
    expect(notice.compareDocumentPosition(metric) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
});

it.each(["reload", "reopen"])("keeps CHK-1 dismissed after CHK-2 (%s)", async (navigation) => {
  let baseline = BL1;
  let saved: ScenarioCheckpoint | undefined;
  const transfers: NonNullable<ScenarioCheckpoint["transfers"]> = [];
  const next = { ...OLDER_CHECKPOINT, baseline: BL2 };
  const path = `/report/${RUN}?view=annual&checkpoint=${CHECKPOINT_ID}#forecast`;
  const historyState = { report: RUN };
  window.history.replaceState(historyState, "", path);
  const { paths, saves, writes } = mockServer({
    context: () =>
      Response.json({
        baseline,
        datedLiquidityInput: SCHEDULE,
        writableSnapshot: SOURCE,
        checkpoints: [...(saved ? [saved] : []), { ...CHECKPOINT, transfers }],
      }),
    save: () => {
      saved = next;
      return next;
    },
    transfers,
    push: (body) => {
      transfers.push({
        ...OPERATION,
        operationId: String(body.operation_id),
        status: "checkpoint_only",
      });
      baseline = BL2;
      return Response.json(
        {
          error: "baseline_changed",
          checkpointBaseline: BL1,
          currentBaseline: BL2,
          rebasedComparison: {
            datedLiquidity: CHECKPOINT.datedLiquidity,
            outputs: { datedCashComparison: [] },
          },
        },
        { status: 409 },
      );
    },
  });
  const forecast = mountForecast();
  await enterSandbox();
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  const decline = await screen.findByRole("button", { name: "Decline rebase" });
  await waitFor(() => expect(decline).toBeEnabled());
  fireEvent.click(decline);
  expect(loadPendingTransfer(RUN)).toBeNull();
  forecast.unmount();

  const reopened = mountForecast();
  await enterSandbox();
  await screen.findByText(`${CHECKPOINT.title} · Revision 1`);
  const saveNew = await screen.findByRole("button", { name: "Save checkpoint" });
  expect(saveNew).toBeEnabled();
  expect(paths).toContain(`${COLLECTION}/${CHECKPOINT_ID}`);
  expect(screen.queryByText("Only the checkpoint is saved.")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry transfer" })).toBeNull();
  fireEvent.click(saveNew);
  expect(await screen.findByText(`${next.title} · Revision 1`)).toBeVisible();
  expect(saves).toHaveLength(1);
  expect(saves[0]).toMatchObject({ edition: BL2.edition, run_digest: BL2.runDigest });
  reopened.unmount();

  if (navigation === "reopen") {
    window.history.replaceState(historyState, "", path);
  } else {
    const { pathname, search, hash } = window.location;
    expect(`${pathname}${search}${hash}`).toBe(path.replace(CHECKPOINT_ID, next.id));
    expect(window.history.state).toEqual(historyState);
  }
  mountForecast();
  await enterSandbox();
  const selected = navigation === "reopen" ? CHECKPOINT : next;
  expect(await screen.findByText(`${selected.title} · Revision 1`)).toBeVisible();
  expect(await screen.findByRole("button", { name: "Transfer to Snapshot" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Save checkpoint" })).toBeEnabled();
  expect(screen.queryByText("Only the checkpoint is saved.")).toBeNull();
  expect(writes).toHaveLength(1);
});

it("reads legacy declines and retains the 32 most recent distinct pairs", () => {
  const legacy = { checkpointId: CHECKPOINT_ID, operationId: "legacy" };
  localStorage.setItem(`credit-os:declined-scenario-transfer:${RUN}`, JSON.stringify(legacy));
  expect(isDeclinedTransfer(RUN, CHECKPOINT_ID, "legacy")).toBe(true);

  const otherId = OLDER_CHECKPOINT.id;
  for (let i = 0; i < 32; i++) {
    saveDeclinedTransfer(RUN, { checkpointId: otherId, operationId: String(i) });
  }
  expect(isDeclinedTransfer(RUN, CHECKPOINT_ID, "legacy")).toBe(false);
  saveDeclinedTransfer(RUN, { checkpointId: otherId, operationId: "0" });
  expect(isDeclinedTransfer(RUN, otherId, "1")).toBe(true);
  saveDeclinedTransfer(RUN, { checkpointId: CHECKPOINT_ID, operationId: "0" });
  expect(isDeclinedTransfer(RUN, otherId, "1")).toBe(false);
  expect(isDeclinedTransfer(RUN, otherId, "0")).toBe(true);

  clearDeclinedTransfer(RUN, otherId);
  expect(isDeclinedTransfer(RUN, otherId, "0")).toBe(false);
  expect(isDeclinedTransfer(RUN, CHECKPOINT_ID, "0")).toBe(true);
});

it("names same-issuer saves using their distinct capex and driver assumptions", async () => {
  const issuer = "Northbridge";
  const capex = { date: "2027-06-30", amount: "10", unit: "USD millions" };
  const { saves } = mockServer();
  const { result } = renderHook(() =>
    useForecastSandbox(annualCashflow(false), undefined, "USD millions", RUN, issuer),
  );
  await waitFor(() => {
    expect(result.current.canSaveCheckpoint).toBe(true);
  });
  act(() => {
    result.current.setMode("sandbox");
    result.current.putCapex(capex);
  });
  await act(async () => {
    await result.current.save();
  });
  act(() => {
    result.current.putCapex({ ...capex, amount: "12" }, 0);
    result.current.setDelta("taxWcPp", 5, "pp");
  });
  await act(async () => {
    await result.current.save();
  });

  expect(saves.map(({ title }) => title)).toEqual([
    "Northbridge · Capex 2027-06-30 (10 USD millions)",
    "Northbridge · Capex 2027-06-30 (12 USD millions) · Tax & working capital +5 pp",
  ]);
});

async function trySavingAnnualDriver() {
  await enterSandbox();
  const driver = screen.getByRole("spinbutton", { name: "Tax & working capital (pp)" });
  fireEvent.change(driver, { target: { value: "5" } });
  expect(driver).toHaveValue(5);
  fireEvent.click(await screen.findByRole("button", { name: "Save checkpoint" }));
}

it("refuses stale annual drivers after remounting Forecast on the same report", async () => {
  let baseline = BL1;
  const { saves } = mockServer({
    context: () =>
      Response.json({
        baseline,
        datedLiquidityInput: SCHEDULE,
        writableSnapshot: SOURCE,
        checkpoints: [],
      }),
  });
  const view = annualForecastView();
  const { unmount } = mountForecast(view, BL1.runDigest);
  await enterSandbox();
  await screen.findByRole("button", { name: "Save checkpoint" });
  expect(screen.queryByText(ANNUAL_OMISSION)).toBeNull();
  unmount();

  baseline = BL2;
  mountForecast(view, BL1.runDigest);
  await trySavingAnnualDriver();
  expect(saves).toEqual([]);
  expect(screen.getByText(/Reload the report to recalculate annual drivers/)).toBeVisible();
  const dated = within(screen.getByRole("region", { name: "Dated liquidity" }));
  expect(dated.getByText(ANNUAL_OMISSION)).toBeVisible();
  expect(screen.getAllByText(ANNUAL_OMISSION)).toHaveLength(1);

  click("Undo");
  fireEvent.change(dated.getByLabelText("Capex date"), { target: { value: "2027-06-30" } });
  fireEvent.change(dated.getByLabelText("Capex amount"), { target: { value: "10" } });
  fireEvent.change(dated.getByRole("combobox", { name: "Capex unit" }), {
    target: { value: "USD millions" },
  });
  click("Add dated capex");
  click("Save checkpoint");
  expect(saves).toHaveLength(1);
  expect(saves[0]).toMatchObject({
    edition: BL2.edition,
    run_digest: BL2.runDigest,
    dated_capex: CAPEX.slice(0, 1),
    driver_deltas: [],
    outputs: { tax_wc: null, annualComparison: [], annualComparisonUnavailable: true },
  });
  expect(await screen.findByText("Northbridge scenario checkpoint · Revision 1")).toBeVisible();
});

it("discloses omitted annual figures when first opening a stale Forecast without a schedule", async () => {
  const { saves } = mockServer({
    context: () =>
      Response.json({
        baseline: BL2,
        datedLiquidityInput: null,
        writableSnapshot: SOURCE,
        checkpoints: [],
      }),
  });
  mountForecast(annualForecastView(), BL1.runDigest);
  await trySavingAnnualDriver();
  expect(saves).toEqual([]);
  expect(screen.getByText(/Reload the report to recalculate annual drivers/)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Dated liquidity" })).toBeNull();
  const panel = within(screen.getByRole("region", { name: "Scenario checkpoint" }));
  expect(panel.getByText(ANNUAL_OMISSION)).toBeVisible();
  expect(screen.getAllByText(ANNUAL_OMISSION)).toHaveLength(1);

  click("Undo");
  click("Save checkpoint");
  expect(saves).toHaveLength(1);
  expect(saves[0]).toMatchObject({
    edition: BL2.edition,
    run_digest: BL2.runDigest,
    dated_capex: [],
    driver_deltas: [],
    outputs: { tax_wc: null, annualComparison: [], annualComparisonUnavailable: true },
  });
  expect(await panel.findByText("Northbridge scenario checkpoint · Revision 1")).toBeVisible();
});

it("refuses annual driver saves when the report delivery digest is explicitly null", async () => {
  const { saves } = mockServer();
  mountForecast(annualForecastView(), null);
  await trySavingAnnualDriver();
  expect(saves).toEqual([]);
  expect(screen.getByText(/Reload the report to recalculate annual drivers/)).toBeVisible();
});

it("allows a new checkpoint when a pending transfer has no writable Snapshot draft", async () => {
  savePendingTransfer(RUN, OPERATION);
  const transfers = [{ ...OPERATION, status: "checkpoint_only" as const }];
  mockServer({ initial: [CHECKPOINT], transfers, writableSnapshot: null });
  mountForecast();
  await enterSandbox();
  expect(await screen.findByText("Only the checkpoint is saved.")).toBeVisible();
  expect(await screen.findByRole("button", { name: "Save checkpoint" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Open Snapshot" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Retry transfer" })).toBeNull();
});

it("EX-K4-22 offers Open Snapshot when the run has no writable draft", async () => {
  mockServer({ initial: [CHECKPOINT], writableSnapshot: null });
  mountForecast();
  await enterSandbox();
  const open = screen.getByRole("button", { name: "Open Snapshot" });
  expect(open).toBeEnabled();
  expect(open).not.toHaveAccessibleName(/save/i);
  expect(open).not.toHaveAccessibleDescription(/save/i);
  expect(screen.queryByRole("button", { name: /transfer to snapshot|save.*snapshot/i })).toBeNull();
});

it.each([true, false])(
  "EX-R2-01 and EX-K4-23 retry the same operation; browser marker=%s",
  async (stored) => {
    if (stored) savePendingTransfer(RUN, OPERATION);
    const transfers = [{ ...OPERATION, status: "checkpoint_only" as const }];
    const server = mockServer({ initial: [{ ...CHECKPOINT, transfers }], transfers });
    mountForecast();
    await enterSandbox();
    expect(await screen.findByText("Only the checkpoint is saved.")).toBeVisible();
    expect(screen.queryByText("Saved to Snapshot")).toBeNull();
    expect(server.writes).toEqual([]);
    fireEvent.click(await screen.findByRole("button", { name: "Retry transfer" }));
    expect(await screen.findByText("Saved to Snapshot")).toBeVisible();
    expect(server.writes).toEqual([
      {
        operation_id: OPERATION.operationId,
        source_snapshot_revision_id: SOURCE.id,
        expected_snapshot_version: SOURCE.version,
      },
    ]);
  },
);

it("reports only the checkpoint saved on reload when the transfer POST never reached the server", async () => {
  const { writes } = mockServer({
    initial: [CHECKPOINT],
    push: () => Promise.reject(new TypeError("Failed to fetch")),
  });
  const forecast = mountForecast();
  await enterSandbox();
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  await screen.findByRole("button", { name: "Check transfer status" });
  forecast.unmount();
  mountForecast();
  expect(await screen.findByText("Only the checkpoint is saved.")).toBeVisible();
  expect(await screen.findByRole("button", { name: "Retry transfer" })).toBeEnabled();
  expect(screen.queryByText("Saved to Snapshot")).toBeNull();
  expect(writes).toHaveLength(1);
});

it.each(["unavailable", "unconfirmed"] as const)(
  "leaves the transfer outcome open when reconciliation returns %s",
  async (status) => {
    savePendingTransfer(RUN, OPERATION);
    const transfers = [{ ...OPERATION, status }];
    mockServer({ initial: [CHECKPOINT], transfers, writableSnapshot: null });
    mountForecast();
    expect(
      await screen.findByText(/Snapshot transfer (is unavailable|could not be confirmed)/),
    ).toBeVisible();
    expect(screen.queryByText("Only the checkpoint is saved.")).toBeNull();
    expect(screen.queryByText("Saved to Snapshot")).toBeNull();
    if (status === "unavailable") {
      await enterSandbox();
      expect(await screen.findByRole("button", { name: "Save checkpoint" })).toBeEnabled();
    }
  },
);

it.each([true, false])(
  "EX-R2-02 and EX-K4-24 recovers post-commit via GET; browser marker=%s",
  async (stored) => {
    if (stored) savePendingTransfer(RUN, OPERATION);
    const transfers = [committed(OPERATION.operationId)];
    const server = mockServer({ initial: [{ ...CHECKPOINT, transfers }], transfers });
    mountForecast();
    expect(await screen.findByText("Saved to Snapshot")).toBeVisible();
    expect(screen.queryByText("Only the checkpoint is saved.")).toBeNull();
    expect(server.paths).toContain(`${COLLECTION}/${CHECKPOINT_ID}`);
    expect(server.paths).toContain(`${SNAPSHOTS}/${COMMITTED_ID}`);
    expect(server.writes).toEqual([]);
  },
);

it("EX-R2-03..05 preserves the checkpoint and never retries a version conflict automatically", async () => {
  const server = mockServer({
    initial: [CHECKPOINT],
    push: () =>
      Response.json(
        {
          error: "version_conflict",
          manualReconciliationRequired: true,
        },
        { status: 409 },
      ),
  });
  mountForecast(annualForecastView());
  await enterSandbox();
  const driver = screen.getByRole("spinbutton", { name: "Tax & working capital (pp)" });
  fireEvent.change(driver, { target: { value: "5" } });
  fireEvent.click(await screen.findByRole("button", { name: "Transfer to Snapshot" }));
  expect(
    await screen.findByText(
      "Snapshot changed since you opened it. Manual reconciliation is required.",
    ),
  ).toBeVisible();
  expect(screen.getByText("Northbridge scenario checkpoint · Revision 1")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry transfer" })).toBeNull();
  expect(server.paths.some((path) => path.startsWith(`${SNAPSHOTS}/`))).toBe(false);
  expect(server.writes).toHaveLength(1);
  expect(server.paths.filter((path) => path === CONTEXT)).toHaveLength(2);
  expect(driver).toHaveValue(5);
});

it("loads authorized checkpoint findings and destinations in Luna-only Model mode", async () => {
  const laterRevision = { ...CHECKPOINT, id: OLDER_CHECKPOINT.id, revision: 2 };
  const checkpoints = [CHECKPOINT, laterRevision];
  const server = mockServer({ initial: checkpoints });
  render(<ModelMode workspace={WORKSPACE} />);
  const section = within(screen.getByRole("region", { name: "Saved scenario checkpoints" }));
  expect(await section.findAllByRole("heading", { name: "Northbridge Credit" })).toHaveLength(2);
  expect(section.queryByText(new RegExp(`${CHECKPOINT.issuerId}|${RUN}`))).toBeNull();
  const items = section.getAllByRole("listitem");
  expect(items).toHaveLength(2);
  for (const [index, element] of items.entries()) {
    const { id, title, revision } = index === 0 ? CHECKPOINT : laterRevision;
    const item = within(element);
    expect(item.getByText(`${title} · Revision ${String(revision)} · Edition 1`)).toBeVisible();
    expect(item.getByText("First shortfall · 2027-09-15")).toBeVisible();
    expect(item.getByRole("link", { name: "Open Forecast" })).toHaveAttribute(
      "href",
      `/report/${RUN}?checkpoint=${id}#forecast`,
    );
    expect(item.getByRole("link", { name: "Open Snapshot" })).toHaveAttribute(
      "href",
      "/connected/deliverables/synthetic-ae7/credit-snapshot.html",
    );
    expect(item.queryByText(new RegExp(id))).toBeNull();
  }
  expect(screen.getByRole("heading", { name: "GPT-6 Luna" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Alternative" })).toBeDisabled();
  expect(server.paths).toEqual([COLLECTION]);
});

it.each(["listed", "fetched", "different run", "not found"])(
  "opens the requested Forecast checkpoint when authorized for this run (%s)",
  async (source) => {
    const initial = source === "listed" ? [CHECKPOINT, OLDER_CHECKPOINT] : [CHECKPOINT];
    const readCheckpoint = vi.fn((id: string) => {
      expect(id).toBe(OLDER_CHECKPOINT.id);
      if (source === "not found") return Response.json({ error: "Not found" }, { status: 404 });
      const baseline = source === "different run" ? { ...BL1, runFolder: "other-run" } : BL1;
      return Response.json({ ...OLDER_CHECKPOINT, baseline });
    });
    mockServer({ initial, readCheckpoint });
    const path = `/report/${RUN}?checkpoint=${OLDER_CHECKPOINT.id}#forecast`;
    window.history.replaceState({}, "", path);
    mountForecast();
    await enterSandbox();
    const selected = source === "listed" || source === "fetched" ? OLDER_CHECKPOINT : CHECKPOINT;
    expect(await screen.findByText(`${selected.title} · Revision 1`)).toBeVisible();
    expect(readCheckpoint).toHaveBeenCalledTimes(source === "listed" ? 0 : 1);
  },
);
