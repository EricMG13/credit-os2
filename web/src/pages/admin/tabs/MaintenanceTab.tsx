import type { ReactNode } from "react";
import { useEffect, useId, useRef, useState } from "react";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { RequestError } from "../../connected/api";
import { scrollRegion } from "../../connected/report/overview/useFrameWidth";
import { stamp } from "../../connected/runFigures";
import { focusAgainIfLost } from "../../signal/parts/focus";
import { FormDialog } from "../../signal/parts/FormDialog";
import AdminTabFrame from "../AdminTabFrame";
import type {
  MaintenanceAction,
  MaintenanceJobs,
  MaintenanceMetadata,
  MaintenanceReceipt,
  MaintenanceReply,
  MaintenanceStatus,
  StoreDiagnostic,
} from "./maintenanceApi";
import {
  backupDisplayLabel,
  getMaintenanceJobs,
  getMaintenanceStatus,
  runMaintenanceAction,
} from "./maintenanceApi";

const BUTTON = "min-h-8 min-w-8";
const PANEL = "cs-ops-card grid min-w-0 content-start gap-4";
const HEADING = "text-h4 font-semibold text-text-primary";
const SECONDARY = "text-small text-text-small-strong";
const UNAVAILABLE = "Not enabled on this server.";
const UNKNOWN = "Unknown — not reported by server";
const PERMISSION_DENIED = "Maintenance requires a signed-in Admin account.";
const RESTORE_REASON_REQUIRED = "Enter a reason.";
const RESTORE_REASON_LIMIT = 500;
const RESTORE_REASON_TOO_LONG = "Enter a reason of 500 characters or fewer.";

const STORE_BADGES = {
  healthy: ["Healthy", "bg-pastel-green-fill text-pastel-green-ink"],
  degraded: ["Degraded", "bg-pastel-amber-fill text-pastel-amber-ink"],
  unavailable: ["Unavailable", "bg-pastel-red-fill text-pastel-red-ink"],
  not_configured: ["Not configured", "bg-pastel-grey-fill text-pastel-grey-ink"],
} as const satisfies Record<StoreDiagnostic["status"], readonly [string, string]>;

const RESTORE_DRILL = {
  action: "restore-drill",
  label: "Restore drill",
  description: "Verify a backup by restoring it in an isolated location.",
} as const;

const OPERATIONS = [
  {
    action: "backup",
    label: "Quiesced backup",
    description: "Pause writes while the server backs up the configured stores.",
  },
  {
    action: "integrity-check",
    label: "Integrity check",
    description: "Check the configured SQLite stores for integrity errors.",
  },
  RESTORE_DRILL,
  {
    action: "wal-checkpoint",
    label: "WAL checkpoint",
    description: "Checkpoint the SQLite write-ahead logs.",
  },
  {
    action: "gc",
    label: "GC",
    description: "Remove data eligible for garbage collection.",
  },
  {
    action: "doctor",
    label: "Environment doctor",
    description: "Check the server environment and report any issues it finds.",
  },
] as const satisfies readonly { action: MaintenanceAction; label: string; description: string }[];

type Operation = (typeof OPERATIONS)[number];
type RequestState<T> =
  | (MaintenanceReply<T> & { seq: number })
  | { kind: "idle" }
  | { kind: "loading"; seq: number }
  | { kind: "error"; message: string };

type MaintenanceLoad<T> = (signal: AbortSignal) => Promise<MaintenanceReply<T>>;
type RequestScope = {
  begin: () => { seq: number; signal: AbortSignal; isCurrent: () => boolean };
  deny: () => void;
};

function useMaintenanceRequest<T>({ begin, deny }: RequestScope) {
  const [state, setState] = useState<RequestState<T>>({ kind: "idle" });
  const inFlight = useRef<number | null>(null);

  function reset() {
    inFlight.current = null;
    setState({ kind: "idle" });
  }

  async function run(
    load: MaintenanceLoad<T>,
    { replace = false, onReady }: { replace?: boolean; onReady?: () => void } = {},
  ) {
    if (!replace && inFlight.current !== null) {
      return "A maintenance request is already in progress.";
    }
    const { seq, signal, isCurrent } = begin();
    inFlight.current = seq;
    setState({ kind: "loading", seq });
    let result: RequestState<T>;
    try {
      result = { ...(await load(signal)), seq };
    } catch (failure) {
      if (!isCurrent()) return null;
      if (failure instanceof RequestError && (failure.status === 401 || failure.status === 403)) {
        deny();
        return null;
      }
      const message =
        !(failure instanceof RequestError) && failure instanceof Error
          ? failure.message
          : "The maintenance request failed. Try again.";
      result = { kind: "error", message };
    }
    if (!isCurrent() || inFlight.current !== seq) return null;
    inFlight.current = null;
    setState(result);
    if (result.kind === "ready") onReady?.();
    if (result.kind === "error") return result.message;
    return result.kind === "ready" ? null : UNAVAILABLE;
  }

  return { state, run, reset };
}

function RequestFeedback({
  state,
  loadingLabel,
  children,
}: {
  state: RequestState<unknown>;
  loadingLabel: string;
  children?: ReactNode;
}) {
  if (state.kind === "error" || state.kind === "unavailable") {
    return (
      <p role="alert" className="max-w-[74ch] text-small text-error-text">
        {state.kind === "error" ? state.message : UNAVAILABLE}
      </p>
    );
  }
  return (
    <div role="status" className="grid gap-2">
      {state.kind === "loading" ? (
        <>
          <p className={SECONDARY}>{loadingLabel}</p>
          <Skeleton lines={2} />
        </>
      ) : (
        children
      )}
    </div>
  );
}

function ReadPanel<T>({
  title,
  loadLabel,
  refreshLabel,
  loadingLabel,
  load,
  request,
  children,
  className = "",
  primary = false,
}: {
  title: string;
  loadLabel: string;
  refreshLabel: string;
  loadingLabel: string;
  load: MaintenanceLoad<T>;
  request: ReturnType<typeof useMaintenanceRequest<T>>;
  children: (value: T) => ReactNode;
  className?: string;
  primary?: boolean;
}) {
  const headingId = useId();
  const { state, run } = request;
  const retry = state.kind === "error" || state.kind === "unavailable";
  const label = retry ? "Retry" : state.kind === "ready" ? refreshLabel : loadLabel;

  return (
    <section aria-labelledby={headingId} className={`${PANEL} ${className}`}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={headingId} className={HEADING}>
          {title}
        </h3>
        <Button
          size="sm"
          color={primary && state.kind === "idle" ? "primary" : "secondary"}
          className={BUTTON}
          isLoading={state.kind === "loading"}
          onPress={() => {
            void run(load);
          }}
        >
          {label}
        </Button>
      </header>
      <RequestFeedback state={state} loadingLabel={loadingLabel}>
        {state.kind === "ready" ? <span className="sr-only">{title} loaded</span> : null}
      </RequestFeedback>
      {state.kind === "ready" ? children(state.value) : null}
    </section>
  );
}

function MaintenanceTable({
  label,
  columns,
  rows,
}: {
  label: string;
  columns: readonly string[];
  rows: readonly { key: string; cells: readonly [ReactNode, ...ReactNode[]] }[];
}) {
  return (
    <div
      {...scrollRegion(true, `${label} scroll area`)}
      className="max-h-96 overflow-auto rounded-ds-sm border border-border-hairline outline-focus-ring focus-visible:outline-2"
    >
      <table
        aria-label={label}
        className="w-full border-separate border-spacing-0 text-left text-small tabular-nums"
      >
        <thead className="sticky top-0 z-20 bg-surface-subtle text-text-small-strong">
          <tr>
            {columns.map((column, index) => (
              <th
                key={column}
                scope="col"
                className={`border-b border-border-hairline px-3 py-2 font-medium ${
                  index === 0 ? "sticky left-0 bg-surface-subtle" : ""
                }`}
              >
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, cells: [first, ...cells] }) => (
            <tr key={key} className="last:[&>*]:border-b-0">
              <th
                scope="row"
                className="sticky left-0 z-10 max-w-48 border-b border-border-hairline bg-surface-card px-3 py-2 font-medium wrap-anywhere text-text-primary"
              >
                {first}
              </th>
              {cells.map((cell, index) => (
                <td key={columns[index + 1]} className="border-b border-border-hairline px-3 py-2">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StoreTable({ stores }: { stores: StoreDiagnostic[] }) {
  return (
    <MaintenanceTable
      label="SQLite stores"
      columns={["Store", "Zone", "Status"]}
      rows={stores.map(({ store, zone, status }) => {
        const [label, tone] = STORE_BADGES[status];
        return {
          key: store,
          cells: [
            store,
            zone,
            <span className={`inline-block rounded-full px-2 py-1 whitespace-nowrap ${tone}`}>
              {label}
            </span>,
          ],
        };
      })}
    />
  );
}

function JobTables({ schedule, logs }: MaintenanceJobs) {
  return (
    <div className="grid gap-4">
      <div className="grid gap-2">
        <h4 className="text-small font-semibold text-text-primary">Schedule</h4>
        {schedule.length > 0 ? (
          <MaintenanceTable
            label="Job schedule"
            columns={["Job", "Schedule", "Next run"]}
            rows={schedule.map((job, index) => ({
              key: `${job.name}-${String(index)}`,
              cells: [
                job.name,
                job.schedule,
                job.next_run_at ? stamp(job.next_run_at) : "Not reported",
              ],
            }))}
          />
        ) : (
          <p className={SECONDARY}>No job schedule returned.</p>
        )}
      </div>
      <div className="grid gap-2">
        <h4 className="text-small font-semibold text-text-primary">Recent logs</h4>
        {logs.length > 0 ? (
          <MaintenanceTable
            label="Recent job logs"
            columns={["Job", "Time", "Status", "Message"]}
            rows={logs.map((log, index) => ({
              key: `${log.name}-${log.at}-${String(index)}`,
              cells: [log.name, stamp(log.at), log.status, log.message ?? "Not reported"],
            }))}
          />
        ) : (
          <p className={SECONDARY}>No recent job logs returned.</p>
        )}
      </div>
    </div>
  );
}

function OperationsPanel({
  metadata,
  missingBackup,
  missingAuthority,
  refreshing,
  request,
  refreshAfterBackup,
}: {
  metadata: MaintenanceMetadata;
  missingBackup: string;
  missingAuthority: string;
  refreshing: boolean;
  request: ReturnType<typeof useMaintenanceRequest<MaintenanceReceipt>>;
  refreshAfterBackup: () => void;
}) {
  const headingId = useId();
  const dialogId = useId();
  const descriptionId = useId();
  const backupId = useId();
  const restoreButton = useRef<HTMLButtonElement>(null);
  const [selectedBackupId, setSelectedBackupId] = useState("");
  const [restoreBackupId, setRestoreBackupId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Operation | null>(null);
  const [lastOperation, setLastOperation] = useState<Operation | null>(null);
  const { state, run } = request;

  const backups = metadata.backups?.filter(({ verified }) => verified) ?? [];
  const selectedBackup = backups.find(({ id }) => id === selectedBackupId)?.id ?? "";
  const lastBackup = metadata.lastVerifiedBackup;
  const authority = metadata.authorityState;
  const lastBackupPlaceholder = lastBackup === null ? "No verified backup" : missingBackup;
  const authorityPlaceholder = authority === null ? "Unavailable" : missingAuthority;
  const backupPlaceholder =
    missingBackup === UNKNOWN ? "No verified backups reported by server" : missingBackup;
  const defaultOption =
    backups.length > 0
      ? "Use server default"
      : metadata.backups === undefined
        ? backupPlaceholder
        : "No verified backups";

  return (
    <section aria-labelledby={headingId} className={PANEL}>
      <h3 id={headingId} className={HEADING}>
        Maintenance operations
      </h3>
      <dl className="grid gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle p-3">
        <div className="min-w-0">
          <dt className="text-caption text-text-small-strong">Last verified backup</dt>
          <dd className="text-small wrap-anywhere text-text-primary">
            {lastBackup ? (
              <>
                <code>{backupDisplayLabel(lastBackup.id)}</code> · {stamp(lastBackup.verifiedAt)}
              </>
            ) : (
              lastBackupPlaceholder
            )}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-caption text-text-small-strong">Authority reconciliation</dt>
          <dd className="text-small wrap-anywhere text-text-primary">
            {authority ? (
              <>
                {authority.complete ? "Complete" : "Incomplete"}
                {authority.revision ? (
                  <>
                    {" "}
                    · Revision <code>{authority.revision}</code>
                  </>
                ) : null}
              </>
            ) : (
              authorityPlaceholder
            )}
          </dd>
        </div>
      </dl>
      <div className="grid min-w-0 gap-1">
        <label htmlFor={backupId} className="text-small font-medium text-text-primary">
          Backup snapshot
        </label>
        <select
          id={backupId}
          className="min-h-8 w-full min-w-0 rounded-ds-sm border border-border-control bg-surface-card px-2 text-small text-text-primary outline-focus-ring focus-visible:outline-2 disabled:bg-surface-subtle disabled:text-text-disabled"
          disabled={refreshing || backups.length === 0}
          value={selectedBackup}
          onChange={(event) => {
            setSelectedBackupId(event.currentTarget.value);
          }}
        >
          <option value="">{defaultOption}</option>
          {backups.map(({ id }) => (
            <option key={id} value={id}>
              {backupDisplayLabel(id)}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-wrap gap-2">
        {OPERATIONS.map((operation) => (
          <Button
            key={operation.action}
            ref={operation === RESTORE_DRILL ? restoreButton : undefined}
            size="sm"
            color="secondary"
            className={BUTTON}
            isLoading={state.kind === "loading" && operation === lastOperation}
            isDisabled={
              (state.kind === "loading" && operation !== lastOperation) ||
              (operation === RESTORE_DRILL && refreshing)
            }
            onPress={() => {
              if (operation === RESTORE_DRILL) setRestoreBackupId(selectedBackup);
              else setSelected(operation);
            }}
          >
            {operation.label}
          </Button>
        ))}
      </div>
      {lastOperation ? (
        <div className="grid gap-2 border-t border-border-hairline pt-3">
          <h4 className="text-small font-semibold text-text-primary">
            {lastOperation.label} result
          </h4>
          <RequestFeedback state={state} loadingLabel="Waiting for the server…">
            {state.kind === "ready" ? (
              <div className="grid gap-2 text-small text-text-primary">
                {state.value.status ? <p>{state.value.status}</p> : null}
                {state.value.message ? <p className="max-w-[74ch]">{state.value.message}</p> : null}
                {state.value.log && !state.value.message && !state.value.status ? (
                  <p>Operation log available.</p>
                ) : null}
              </div>
            ) : null}
          </RequestFeedback>
          {state.kind === "ready" && state.value.log ? (
            <div
              {...scrollRegion(true, `${lastOperation.label} log`)}
              className="max-h-48 overflow-auto rounded-ds-sm bg-surface-subtle p-3 outline-focus-ring focus-visible:outline-2"
            >
              <pre className="text-small wrap-anywhere whitespace-pre-wrap">{state.value.log}</pre>
            </div>
          ) : null}
        </div>
      ) : null}
      {restoreBackupId !== null && (
        <FormDialog
          open
          lockWhileSending
          title={RESTORE_DRILL.label}
          intro={
            restoreBackupId ? (
              <>
                Restore backup <code>{backupDisplayLabel(restoreBackupId)}</code> in an isolated
                location.
              </>
            ) : (
              RESTORE_DRILL.description
            )
          }
          fields={[
            {
              key: "reason",
              kind: "text",
              label: "Reason",
              hint: "Maximum 500 characters.",
              missing: RESTORE_REASON_REQUIRED,
            },
          ]}
          action="Run restore drill"
          onSend={({ text }) => {
            const reason = text.reason?.trim();
            if (!reason) return Promise.resolve(RESTORE_REASON_REQUIRED);
            if (Array.from(reason).length > RESTORE_REASON_LIMIT) {
              return Promise.resolve(RESTORE_REASON_TOO_LONG);
            }
            setLastOperation(RESTORE_DRILL);
            return run((signal) =>
              runMaintenanceAction("restore-drill", signal, {
                reason,
                ...(restoreBackupId ? { backupId: restoreBackupId } : {}),
              }),
            );
          }}
          onClose={() => {
            setRestoreBackupId(null);
          }}
          onGone={() => {
            focusAgainIfLost(() => restoreButton.current);
          }}
        />
      )}
      {selected !== null && (
        <ModalOverlay
          isOpen
          onOpenChange={(open) => {
            if (!open) setSelected(null);
          }}
        >
          <Modal className="max-w-md">
            <Dialog aria-labelledby={dialogId} aria-describedby={descriptionId}>
              <div className="grid gap-4 p-5">
                <div className="grid gap-2">
                  <h4 id={dialogId} className={HEADING}>
                    {selected.label}
                  </h4>
                  <p id={descriptionId} className={SECONDARY}>
                    {selected.description}
                  </p>
                </div>
                <div className="flex justify-end gap-2">
                  <Button
                    size="sm"
                    color="secondary"
                    className={BUTTON}
                    onPress={() => {
                      setSelected(null);
                    }}
                  >
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    className={BUTTON}
                    onPress={() => {
                      setLastOperation(selected);
                      setSelected(null);
                      void run((signal) => runMaintenanceAction(selected.action, signal), {
                        onReady: selected.action === "backup" ? refreshAfterBackup : undefined,
                      });
                    }}
                  >
                    Confirm
                  </Button>
                </div>
              </div>
            </Dialog>
          </Modal>
        </ModalOverlay>
      )}
    </section>
  );
}

export default function MaintenanceTab() {
  const sequence = useRef(0);
  const generation = useRef(0);
  // Requests share a signal so a denial aborts all requests in the generation.
  const controller = useRef<AbortController | null>(null);
  const [denied, setDenied] = useState(false);
  const [backupRefreshAfter, setBackupRefreshAfter] = useState(0);
  useEffect(
    () => () => {
      controller.current?.abort();
    },
    [],
  );

  function begin() {
    if (!controller.current || controller.current.signal.aborted) {
      controller.current = new AbortController();
    }
    const startedIn = generation.current;
    const { signal } = controller.current;
    return {
      seq: ++sequence.current,
      signal,
      isCurrent: () => generation.current === startedIn && !signal.aborted,
    };
  }

  function deny() {
    generation.current++;
    controller.current?.abort();
    status.reset();
    jobs.reset();
    action.reset();
    setBackupRefreshAfter(0);
    setDenied(true);
  }

  const scope = { begin, deny };
  const status = useMaintenanceRequest<MaintenanceStatus>(scope);
  const jobs = useMaintenanceRequest<MaintenanceJobs>(scope);
  const action = useMaintenanceRequest<MaintenanceReceipt>(scope);
  const statusReady = status.state.kind === "ready" ? status.state : undefined;
  const jobsReady = jobs.state.kind === "ready" ? jobs.state : undefined;
  const [newer, older] =
    (jobsReady?.seq ?? 0) > (statusReady?.seq ?? 0)
      ? [jobsReady, statusReady]
      : [statusReady, jobsReady];

  function latestField<K extends keyof MaintenanceMetadata>(key: K): MaintenanceMetadata[K] {
    const after = key === "authorityState" ? 0 : backupRefreshAfter;
    const value = newer && newer.seq > after ? newer.value[key] : undefined;
    return value === undefined && older && older.seq > after ? older.value[key] : value;
  }

  const statusLoading = status.state.kind === "loading";
  const jobsLoading = jobs.state.kind === "loading" ? jobs.state.seq : 0;
  const refreshing = statusLoading || jobsLoading > backupRefreshAfter;
  const unreadCopy =
    status.state.kind === "idle" && jobs.state.kind === "idle"
      ? "Not loaded yet"
      : "Metadata unavailable";

  function missingCopy(loading: boolean, loaded: boolean) {
    if (loading) return "Loading…";
    return loaded ? UNKNOWN : unreadCopy;
  }

  return (
    <AdminTabFrame
      title="Maintenance"
      description="Check the server’s SQLite stores, run maintenance, and review automated jobs."
    >
      {denied ? (
        <div className={PANEL}>
          <p role="alert" className="text-small text-error-text">
            {PERMISSION_DENIED}
          </p>
          <Button
            size="sm"
            color="secondary"
            className={BUTTON}
            onPress={() => {
              setDenied(false);
              void status.run(getMaintenanceStatus);
            }}
          >
            Retry
          </Button>
        </div>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <ReadPanel
            title="Store diagnostics"
            loadLabel="Load maintenance status"
            refreshLabel="Refresh"
            loadingLabel="Checking SQLite stores…"
            load={getMaintenanceStatus}
            request={status}
            primary
          >
            {({ stores }) => <StoreTable stores={stores} />}
          </ReadPanel>
          <OperationsPanel
            metadata={{
              backups: latestField("backups"),
              lastVerifiedBackup: latestField("lastVerifiedBackup"),
              authorityState: latestField("authorityState"),
            }}
            missingBackup={missingCopy(refreshing, (newer?.seq ?? 0) > backupRefreshAfter)}
            missingAuthority={missingCopy(statusLoading || jobsLoading > 0, newer !== undefined)}
            refreshing={refreshing}
            request={action}
            refreshAfterBackup={() => {
              setBackupRefreshAfter(sequence.current);
              void status.run(getMaintenanceStatus, { replace: true });
            }}
          />
          <ReadPanel
            title="Automated jobs"
            loadLabel="Load job history"
            refreshLabel="Refresh jobs"
            loadingLabel="Loading job schedule and logs…"
            load={getMaintenanceJobs}
            request={jobs}
            className="xl:col-span-2"
          >
            {(jobs) => <JobTables {...jobs} />}
          </ReadPanel>
        </div>
      )}
    </AdminTabFrame>
  );
}
