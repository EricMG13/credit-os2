import { Suspense, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { TextLink } from "@/pages/run/TextLink";
import { retryableLazy, TabLoadBoundary } from "../../connected/retryableLazy";
import AdminTabFrame from "../AdminTabFrame";
import { ConnectorHealthSection } from "./ConnectorHealthSection";
import {
  APPROVE_FIGI,
  approveExactFigi,
  dataSourcesError,
  isAdminAuthError,
  loadIdentityCandidates,
} from "./dataSourcesApi";
import type { IdentityCandidate } from "./dataSourcesApi";

const MarketSettings = retryableLazy<{ embedded?: boolean }>(() =>
  import("../../connected/MarketFileSettings").then(({ MarketFileSettings }) => ({
    default: MarketFileSettings,
  })),
);
const McpSettings = retryableLazy<{ readOnly?: boolean }>(() =>
  import("../../iq/McpServers").then(({ McpServers }) => ({ default: McpServers })),
);

const manualReview = "Manual review required";
const rejectionLabels = new Map([
  ["candidate_not_found", "Candidate no longer exists"],
  ["candidate_not_pending", "Candidate is no longer pending"],
  ["exact_figi_required", "Exact FIGI could not be verified"],
  ["issuer_required", "Issuer is missing"],
  ["figi_conflict", "FIGI is linked to a different issuer"],
  ["instrument_metadata_required", "Verified instrument details are missing"],
]);

const canApprove = (row: IdentityCandidate) =>
  row.match_kind === "exact_figi" && Boolean(row.figi && row.candidate_issuer_id);

type Batch = { rows: IdentityCandidate[]; reason: string };

function SourcePanel({
  title,
  children,
  onRetry,
}: {
  title: string;
  children: ReactNode;
  onRetry: () => void;
}) {
  const [opened, setOpened] = useState(false);
  return (
    <details
      className="min-w-0 border-b border-border-hairline"
      onToggle={(event) => {
        if (event.currentTarget.open) setOpened(true);
      }}
    >
      <summary className="min-h-8 cursor-pointer py-2 text-small font-medium text-text-link outline-focus-ring focus-visible:outline-2">
        {title}
      </summary>
      {opened ? (
        <div className="pb-3">
          <TabLoadBoundary onRetry={onRetry}>
            <Suspense
              fallback={
                <div role="status" aria-label={`Loading ${title}`}>
                  <Skeleton lines={3} />
                </div>
              }
            >
              {children}
            </Suspense>
          </TabLoadBoundary>
        </div>
      ) : null}
    </details>
  );
}

function BatchReview({
  batch,
  saving,
  close,
  confirm,
}: {
  batch: Batch;
  saving: boolean;
  close: () => void;
  confirm: () => void;
}) {
  const heading = useId();
  return (
    <ModalOverlay
      isOpen
      onOpenChange={(open) => {
        if (!open && !saving) close();
      }}
      isKeyboardDismissDisabled={saving}
    >
      <Modal className="max-w-xl">
        <Dialog aria-labelledby={heading} className="grid gap-4 p-4 sm:p-6">
          <h3 id={heading} className="text-h4 font-semibold text-text-primary">
            Confirm exact FIGI approvals
          </h3>
          <dl className="grid gap-2 text-small">
            {batch.rows.map((row) => (
              <div key={row.id} className="border-b border-border-hairline pb-2">
                <dt className="font-medium wrap-anywhere text-text-primary">
                  {row.raw_name} · <span className="tabular-nums">{row.figi}</span>
                </dt>
                <dd className="wrap-anywhere text-text-secondary">
                  Pending → Approved for {row.candidate_issuer_id}
                </dd>
              </div>
            ))}
            <div>
              <dt className="font-medium text-text-primary">Approval reason</dt>
              <dd className="whitespace-pre-wrap wrap-anywhere text-text-secondary">
                {batch.reason}
              </dd>
            </div>
          </dl>
          <div className="flex flex-wrap justify-end gap-2">
            <Button size="sm" color="secondary" onPress={close} isDisabled={saving}>
              Cancel
            </Button>
            <Button size="sm" onPress={confirm} isDisabled={saving}>
              {saving ? "Approving matches…" : "Approve selected matches"}
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

function QueueTable({
  rows,
  selected,
  outcomes,
  toggle,
}: {
  rows: IdentityCandidate[];
  selected: ReadonlySet<number>;
  outcomes: ReadonlyMap<number, string | null>;
  toggle: (id: number, checked: boolean) => void;
}) {
  return (
    <div
      role="region"
      aria-label="Ranked unmatched candidates"
      // The queue scrolls horizontally and vertically with the keyboard.
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="max-h-96 min-w-0 overflow-auto rounded-ds-sm border border-border-hairline outline-focus-ring focus-visible:outline-2"
    >
      <table className="w-full border-separate border-spacing-0 text-left text-small">
        <thead className="sticky top-0 z-2 bg-surface-subtle text-text-small-strong">
          <tr>
            {["Candidate", "Proposed issuer", "FIGI", "Review"].map((column) => (
              <th
                key={column}
                scope="col"
                className="border-b border-border-hairline px-3 py-2 first:sticky first:left-0 first:bg-surface-subtle"
              >
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const rejection = outcomes.get(row.id);
            const checked = selected.has(row.id);
            return (
              <tr key={row.id} className={checked ? "bg-surface-selected" : undefined}>
                <th
                  scope="row"
                  className={`sticky left-0 z-1 border-b border-border-hairline px-3 py-2 font-medium wrap-anywhere text-text-primary ${checked ? "bg-surface-selected" : "bg-surface-card"}`}
                >
                  {row.raw_name}
                </th>
                <td className="border-b border-border-hairline px-3 py-2 wrap-anywhere">
                  {row.candidate_issuer_id ?? "–"}
                </td>
                <td className="border-b border-border-hairline px-3 py-2 tabular-nums">
                  {row.figi ?? "–"}
                </td>
                <td className="border-b border-border-hairline px-3 py-2">
                  <label className="flex min-h-8 min-w-8 items-center gap-2">
                    <input
                      type="checkbox"
                      name="candidate_ids"
                      value={row.id}
                      aria-label={`Select ${row.raw_name} (candidate ${String(row.id)})`}
                      checked={checked}
                      disabled={!canApprove(row)}
                      onChange={(event) => {
                        toggle(row.id, event.currentTarget.checked);
                      }}
                      className="size-4 shrink-0 accent-action outline-focus-ring focus-visible:outline-2"
                    />
                    {canApprove(row) ? "Exact FIGI" : manualReview}
                  </label>
                  {rejection ? (
                    <p className="text-error-text">
                      {rejectionLabels.get(rejection) ?? "Approval declined by the service"}
                    </p>
                  ) : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function UnmatchedQueue() {
  const heading = useId();
  const [rows, setRows] = useState<IdentityCandidate[] | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<number>>(() => new Set<number>());
  const [reason, setReason] = useState("");
  const [batch, setBatch] = useState<Batch | null>(null);
  const [pending, setPending] = useState<"load" | "approve" | null>(null);
  const [error, setError] = useState("");
  const [outcomes, setOutcomes] = useState<ReadonlyMap<number, string | null>>(
    () => new Map<number, string | null>(),
  );
  const inFlight = useRef(false);
  const selectedRows = rows?.filter((row) => canApprove(row) && selected.has(row.id)) ?? [];
  const approved = [...outcomes.values()].filter((result) => result === null).length;
  const rejected = outcomes.size - approved;

  async function loadQueue() {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending("load");
    setError("");
    setSelected(new Set<number>());
    setReason("");
    setOutcomes(new Map<number, string | null>());
    try {
      setRows(await loadIdentityCandidates());
    } catch (failure) {
      setRows(null);
      setError(dataSourcesError(failure, "The match queue"));
    } finally {
      inFlight.current = false;
      setPending(null);
    }
  }

  async function submitBatch(review: Batch) {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending("approve");
    setError("");
    try {
      const result = await approveExactFigi(
        review.rows.map((row) => row.id),
        review.reason,
      );
      setRows((current) => current?.filter((row) => result.get(row.id) !== null) ?? null);
      setOutcomes(result);
    } catch (failure) {
      if (isAdminAuthError(failure)) setRows(null);
      setOutcomes(new Map<number, string | null>());
      setError(
        `${dataSourcesError(failure, "Batch approval")} Reload the queue before trying again.`,
      );
    } finally {
      inFlight.current = false;
      setBatch(null);
      setPending(null);
      setSelected(new Set<number>());
      setReason("");
    }
  }

  return (
    <section aria-labelledby={heading} className="cs-ops-card grid min-w-0 gap-3">
      <h3 id={heading} className="text-h4 font-semibold text-text-primary">
        Unmatched candidates
      </h3>
      <p className="max-w-[74ch] text-small text-text-secondary">
        Review proposed issuer links. Only exact FIGI matches can be approved in a batch.
      </p>
      {error ? (
        <p role="alert" className="max-w-[74ch] text-small text-error-text">
          {error}
        </p>
      ) : null}
      <div>
        <Button
          size="sm"
          color={rows || error ? "secondary" : "primary"}
          isDisabled={pending !== null || batch !== null}
          onPress={() => {
            void loadQueue();
          }}
        >
          {rows ? "Reload queue" : error ? "Try again" : "Load data sources"}
        </Button>
      </div>
      {pending === "load" ? (
        <div role="status" aria-label="Loading unmatched candidates">
          <Skeleton lines={3} />
        </div>
      ) : null}
      {outcomes.size > 0 && pending !== "load" ? (
        <p
          role={rejected > 0 ? "alert" : "status"}
          className="text-small tabular-nums text-text-primary"
        >
          {approved} approved · {rejected} declined
        </p>
      ) : null}
      {rows?.length === 0 && pending !== "load" ? (
        <p className="text-small text-text-secondary">No unmatched candidates are pending.</p>
      ) : null}
      {rows && rows.length > 0 && pending !== "load" ? (
        <form
          aria-labelledby={heading}
          action={APPROVE_FIGI}
          method="POST"
          onSubmit={(event) => {
            event.preventDefault();
            const trimmedReason = reason.trim();
            if (selectedRows.length > 0 && trimmedReason && !batch && !pending && !error) {
              setBatch({ rows: selectedRows, reason: trimmedReason });
            }
          }}
        >
          <fieldset disabled={Boolean(error)} className="min-w-0">
            <legend className="sr-only">Batch approval</legend>
            <div className="grid gap-3">
              <QueueTable
                rows={rows}
                selected={selected}
                outcomes={outcomes}
                toggle={(id, checked) => {
                  setSelected((current) => {
                    const next = new Set(current);
                    if (checked) next.add(id);
                    else next.delete(id);
                    return next;
                  });
                }}
              />
              {rows.some(canApprove) ? (
                <div className="flex flex-wrap items-end gap-3">
                  <label className="grid w-full max-w-md gap-1 text-small font-medium text-text-primary">
                    Approval reason
                    <input
                      name="reason"
                      type="text"
                      required
                      value={reason}
                      onChange={(event) => {
                        setReason(event.currentTarget.value);
                      }}
                      className="min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2 text-text-primary outline-focus-ring focus-visible:outline-2"
                    />
                  </label>
                  <Button
                    type="submit"
                    size="sm"
                    isDisabled={selectedRows.length === 0 || !reason.trim()}
                  >
                    Review approvals
                  </Button>
                </div>
              ) : null}
            </div>
          </fieldset>
        </form>
      ) : null}
      {batch ? (
        <BatchReview
          batch={batch}
          saving={pending === "approve"}
          close={() => {
            setBatch(null);
          }}
          confirm={() => {
            void submitBatch(batch);
          }}
        />
      ) : null}
    </section>
  );
}

export default function DataSourcesTab() {
  return (
    <AdminTabFrame
      title="Data and sources"
      description="Review instrument matches and manage the data sources used by the desk."
    >
      <UnmatchedQueue />
      <ConnectorHealthSection />
      <div className="min-w-0">
        <SourcePanel
          title="Market file and OpenFIGI"
          onRetry={() => {
            MarketSettings.reset();
          }}
        >
          <MarketSettings.Loaded embedded />
        </SourcePanel>
        <SourcePanel
          title="MCP servers"
          onRetry={() => {
            McpSettings.reset();
          }}
        >
          <McpSettings.Loaded />
        </SourcePanel>
        <TextLink href="/signal#/signal/main/settings/sources" className="min-h-8">
          Manage Signal feeds
        </TextLink>
      </div>
    </AdminTabFrame>
  );
}
