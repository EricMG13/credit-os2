import type {
  DatedCapex,
  DatedLiquidityInput,
  evaluateDatedLiquidity,
} from "@/snapshot/engines/datedRunway";
import { postJson, request, RequestError } from "../api";
import { record } from "../visuals/visualData";

const SCENARIOS = "/connected/iq/scenarios";
const CHECKPOINTS = `${SCENARIOS}/checkpoints`;
const SNAPSHOTS = "/connected/deliverables/snapshot";
const checkpointPath = (id: string) => `${CHECKPOINTS}/${encodeURIComponent(id)}`;

export type BaselineRef = { runFolder: string; edition: number; runDigest: string };
type RevisionId = string | number;
type SnapshotRef = { id: RevisionId; version: number; runDigest: string };
export type DriverDelta = { driver: string; amount: string; unit: string };
type Liquidity = ReturnType<typeof evaluateDatedLiquidity>;

type CashComparison = {
  periodEndDate: string;
  baseline: string;
  scenario: string;
  difference: string;
};

export type ScenarioReceipt = {
  checkpointId: string;
  checkpointRevision: number;
  operationId: string;
  baseline: BaselineRef;
  assumptions: { dated_capex: DatedCapex[] };
  datedMinimum: Liquidity["datedMinimum"];
};
type TransferRequest = {
  operationId: string;
  sourceSnapshotRevisionId: RevisionId;
  expectedSnapshotVersion: number;
  acceptedRebase?: BaselineRef;
};
type TransferIdentity = Omit<TransferRequest, "acceptedRebase">;
type CommittedTransfer = TransferIdentity & {
  status: "transferred";
  committedSnapshotRevisionId: RevisionId;
  committedSnapshotVersion: number;
  receipt: ScenarioReceipt;
};
type UnavailableTransfer = { operationId: string; status: "unavailable" | "unconfirmed" };
type TransferRecord =
  (TransferIdentity & { status: "checkpoint_only" }) | CommittedTransfer | UnavailableTransfer;

export type ScenarioCheckpoint = {
  id: string;
  revision: number;
  issuerId: string;
  issuerName?: string | null;
  title: string;
  baseline: BaselineRef;
  assumptions: { dated_capex: DatedCapex[]; driver_deltas?: DriverDelta[] };
  datedLiquidity: Liquidity | null;
  transfers?: TransferRecord[];
};
type WireSchedule = Omit<
  DatedLiquidityInput,
  | "openingCash"
  | "revolverAvailable"
  | "revolverRate"
  | "minimumCash"
  | "quarterlyFcf"
  | "datedCapex"
  | "undatedReceipts"
> & {
  opening_cash: string;
  revolver_available: string | null;
  revolver_rate: string;
  minimum_cash: string;
  quarterly_fcf: DatedLiquidityInput["quarterlyFcf"];
  dated_capex: DatedCapex[];
  undated_receipts: DatedLiquidityInput["undatedReceipts"];
};
type Context = {
  baseline: BaselineRef;
  datedLiquidityInput: DatedLiquidityInput | null;
  writableSnapshot: SnapshotRef | null;
  checkpoints: ScenarioCheckpoint[];
};
type ContextWire = Omit<Context, "datedLiquidityInput"> & {
  datedLiquidityInput: WireSchedule | null;
};
type RebasedComparison = {
  datedLiquidity: Liquidity | null;
  blocked?: string | null;
  annualComparisonUnavailable?: boolean;
  outputs: {
    datedCashComparison: CashComparison[];
    annualComparisonUnavailable?: string | boolean;
  };
};
type RebaseConflict = {
  error: "baseline_changed";
  checkpointBaseline: BaselineRef;
  currentBaseline: BaselineRef;
  rebasedComparison: RebasedComparison;
};
type VersionConflict = { error: "version_conflict"; manualReconciliationRequired: true };
type TransferResult = CommittedTransfer | UnavailableTransfer | RebaseConflict | VersionConflict;
export type CheckpointEdits = {
  title: string;
  taxMode: "separate" | "combined";
  driverDeltas: DriverDelta[];
  datedCapex: DatedCapex[];
  outputs: Record<string, unknown>;
};

type SaveRequest = CheckpointEdits & { operationId: string; baseline: BaselineRef };

export async function getScenarioContext(
  runFolder: string,
  signal?: AbortSignal,
): Promise<Context> {
  const query = new URLSearchParams({ run_folder: runFolder });
  const context = await request<ContextWire>(`${SCENARIOS}/context?${query.toString()}`, {
    signal,
  });
  const input = context.datedLiquidityInput;
  if (context.baseline.runFolder !== runFolder) {
    throw new Error("The scenario baseline could not be verified.");
  }
  if (input === null) return { ...context, datedLiquidityInput: null };
  return {
    ...context,
    datedLiquidityInput: {
      currency: input.currency,
      unit: input.unit,
      openingCash: input.opening_cash,
      revolverAvailable: input.revolver_available,
      revolverRate: input.revolver_rate,
      minimumCash: input.minimum_cash,
      quarterlyFcf: input.quarterly_fcf,
      maturities: input.maturities,
      datedCapex: input.dated_capex,
      undatedReceipts: input.undated_receipts,
    },
  };
}

export async function listCheckpoints(issuerId?: string, signal?: AbortSignal) {
  const query = issuerId ? `?${new URLSearchParams({ issuer_id: issuerId }).toString()}` : "";
  const { checkpoints } = await request<{ checkpoints: ScenarioCheckpoint[] }>(
    `${CHECKPOINTS}${query}`,
    { signal },
  );
  return checkpoints;
}

export function getCheckpoint(id: string, signal?: AbortSignal) {
  return request<ScenarioCheckpoint>(checkpointPath(id), { signal });
}

export async function getScenarioCsrf(signal?: AbortSignal) {
  const response = await fetch(SNAPSHOTS, { cache: "no-store", signal });
  const token = response.headers.get("X-CSRF-Token");
  if (!response.ok || !token) {
    throw new RequestError("Snapshot authoring is unavailable.", response.status);
  }
  return token;
}

function authoringPost(body: object, csrf: string) {
  const init = postJson(body);
  const headers = new Headers(init.headers);
  headers.set("X-CSRF-Token", csrf);
  return { ...init, headers };
}

export function saveCheckpoint(input: SaveRequest, csrf: string) {
  return request<ScenarioCheckpoint>(
    CHECKPOINTS,
    authoringPost(
      {
        operation_id: input.operationId,
        run_folder: input.baseline.runFolder,
        edition: input.baseline.edition,
        run_digest: input.baseline.runDigest,
        title: input.title,
        tax_wc_mode: input.taxMode,
        driver_deltas: input.driverDeltas,
        dated_capex: input.datedCapex,
        outputs: input.outputs,
      },
      csrf,
    ),
  );
}

export async function transferCheckpoint(
  id: string,
  input: TransferRequest,
  csrf: string,
): Promise<TransferResult> {
  const response = await fetch(`${checkpointPath(id)}/transfer`, {
    cache: "no-store",
    ...authoringPost(
      {
        operation_id: input.operationId,
        source_snapshot_revision_id: input.sourceSnapshotRevisionId,
        expected_snapshot_version: input.expectedSnapshotVersion,
        accepted_rebase_edition: input.acceptedRebase?.edition,
        accepted_rebase_digest: input.acceptedRebase?.runDigest,
      },
      csrf,
    ),
  });
  if (response.ok) {
    const transfer = (await response.json()) as Partial<CommittedTransfer | UnavailableTransfer>;
    if (transfer.status === "transferred") return transfer as CommittedTransfer;
    if (transfer.status === "unavailable" || transfer.status === "unconfirmed") {
      return transfer as UnavailableTransfer;
    }
  }
  if (response.status === 409) {
    const conflict = (await response.json()) as { error?: unknown };
    if (conflict.error === "baseline_changed" || conflict.error === "version_conflict") {
      return conflict as RebaseConflict | VersionConflict;
    }
  }
  throw new RequestError("The Snapshot transfer could not be confirmed.", response.status);
}

export async function readBackSnapshot(
  transfer: CommittedTransfer,
  checkpoint: ScenarioCheckpoint,
  signal?: AbortSignal,
  acceptedBaseline?: BaselineRef,
) {
  const id = encodeURIComponent(String(transfer.committedSnapshotRevisionId));
  const reply = await request<{
    id: RevisionId;
    version: number;
    state: string;
    run_digest: string;
    analyst_state?: unknown;
  }>(`${SNAPSHOTS}/${id}`, { signal });
  const receipt = record(reply.analyst_state).scenarioTransfer as
    Partial<ScenarioReceipt> | undefined;
  const savedCapex = checkpoint.assumptions.dated_capex;
  const transferredCapex = receipt?.assumptions?.dated_capex;
  const baseline = acceptedBaseline ?? transfer.receipt.baseline;
  if (
    String(reply.id) !== String(transfer.committedSnapshotRevisionId) ||
    reply.version !== transfer.committedSnapshotVersion ||
    (reply.state !== "draft" && reply.state !== "published") ||
    !receipt?.baseline ||
    !Array.isArray(transferredCapex) ||
    receipt.checkpointId !== checkpoint.id ||
    receipt.checkpointRevision !== checkpoint.revision ||
    receipt.operationId !== transfer.operationId ||
    receipt.baseline.runFolder !== checkpoint.baseline.runFolder ||
    receipt.baseline.runDigest !== reply.run_digest ||
    receipt.baseline.runDigest !== baseline.runDigest ||
    receipt.baseline.edition !== baseline.edition ||
    JSON.stringify(receipt.datedMinimum) !== JSON.stringify(transfer.receipt.datedMinimum) ||
    transferredCapex.length !== savedCapex.length ||
    savedCapex.some(({ date, amount, unit }, index) => {
      const transferred = transferredCapex[index];
      return (
        transferred?.date !== date || transferred.amount !== amount || transferred.unit !== unit
      );
    })
  ) {
    throw new Error("The Snapshot revision could not be verified.");
  }
  return {
    receipt: receipt as ScenarioReceipt,
    id: reply.id,
    version: reply.version,
    state: reply.state,
  } as const;
}

export type PendingTransfer = TransferRequest & { checkpointId: string; versionConflict?: true };
const pendingKey = (runFolder: string) => `credit-os:scenario-transfer:${runFolder}`;

export function savePendingTransfer(runFolder: string, transfer: PendingTransfer) {
  sessionStorage.setItem(pendingKey(runFolder), JSON.stringify(transfer));
}

export function loadPendingTransfer(runFolder: string): PendingTransfer | null {
  const key = pendingKey(runFolder);
  const stored = sessionStorage.getItem(key);
  if (stored === null) return null;
  let data: Record<string, unknown>;
  try {
    data = record(JSON.parse(stored));
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    data = {};
  }
  if (
    typeof data.checkpointId === "string" &&
    typeof data.operationId === "string" &&
    (typeof data.sourceSnapshotRevisionId === "string" ||
      typeof data.sourceSnapshotRevisionId === "number") &&
    typeof data.expectedSnapshotVersion === "number"
  )
    return data as PendingTransfer;
  sessionStorage.removeItem(key);
  return null;
}

export function clearPendingTransfer(runFolder: string) {
  sessionStorage.removeItem(pendingKey(runFolder));
}

type DeclinedTransfer = Pick<PendingTransfer, "checkpointId" | "operationId">;
const declinedKey = (runFolder: string) => `credit-os:declined-scenario-transfer:${runFolder}`;
const MAX_DECLINED_TRANSFERS = 32;

function withDeclinedStorage<T>(action: () => T): T | null {
  try {
    return action();
  } catch (error) {
    if (!(error instanceof DOMException) && !(error instanceof SyntaxError)) throw error;
    return null;
  }
}

export function saveDeclinedTransfer(runFolder: string, declined: DeclinedTransfer) {
  withDeclinedStorage(() => {
    const others = loadDeclinedTransfers(runFolder).filter(
      ({ checkpointId, operationId }) =>
        checkpointId !== declined.checkpointId || operationId !== declined.operationId,
    );
    const recent = [...others, declined].slice(-MAX_DECLINED_TRANSFERS);
    localStorage.setItem(declinedKey(runFolder), JSON.stringify(recent));
  });
}

function loadDeclinedTransfers(runFolder: string): DeclinedTransfer[] {
  return (
    withDeclinedStorage(() => {
      const stored: unknown = JSON.parse(localStorage.getItem(declinedKey(runFolder)) ?? "[]");
      const entries: unknown[] = Array.isArray(stored) ? stored : [stored];
      return entries.flatMap((entry) => {
        const { checkpointId, operationId } = record(entry);
        return typeof checkpointId === "string" && typeof operationId === "string"
          ? [{ checkpointId, operationId }]
          : [];
      });
    }) ?? []
  );
}

export function isDeclinedTransfer(runFolder: string, checkpointId: string, operationId: string) {
  return loadDeclinedTransfers(runFolder).some(
    (entry) => entry.checkpointId === checkpointId && entry.operationId === operationId,
  );
}

export function clearDeclinedTransfer(runFolder: string, checkpointId?: string) {
  withDeclinedStorage(() => {
    const remaining =
      checkpointId === undefined
        ? []
        : loadDeclinedTransfers(runFolder).filter((entry) => entry.checkpointId !== checkpointId);
    const key = declinedKey(runFolder);
    if (remaining.length) localStorage.setItem(key, JSON.stringify(remaining));
    else localStorage.removeItem(key);
  });
}
