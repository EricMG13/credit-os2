import { useCallback, useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { useResource } from "../connected/useResource";
import { clearStop, getStops, type AdminStopsReply, type Failure } from "./api";
import { McpServers } from "./McpServers";
import { IQ_OFF_TITLE, iqOffReason, isFailure, isPageMissingFailure } from "./refusals";

type StopsLoad = { ok: true; data: AdminStopsReply } | { ok: false; failure: Failure };

const HEADER_ROW = "border-b border-[var(--cs-border)] text-caption text-text-small-strong";
const FIELD =
  "min-h-9 w-56 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-1.5 text-small text-[var(--cs-ink)] " +
  "placeholder:text-[var(--cs-ink-muted)] focus:border-[var(--cs-accent)] focus:outline-none";

function AdminFrame({ children }: { children: ReactNode }) {
  return (
    <div className="cs-ops-page mx-auto w-full max-w-5xl gap-6">
      <header className="cs-ops-header items-center">
        <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">IQ administration</h1>
      </header>
      {children}
    </div>
  );
}

function IqOffState({ reason }: { reason?: string }) {
  const reasonSentence = iqOffReason(reason);
  return (
    <AdminFrame>
      <section
        role="alert"
        aria-label="IQ unavailable"
        className="cs-ops-card flex flex-col gap-2 shadow-none"
      >
        <p className="text-body font-semibold text-[var(--cs-ink)]">{IQ_OFF_TITLE}</p>
        {reasonSentence !== null && (
          <p className="text-small text-[var(--cs-ink-secondary)]">{reasonSentence}</p>
        )}
      </section>
    </AdminFrame>
  );
}

function LoadErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <AdminFrame>
      <section role="alert" className="cs-ops-card flex flex-col items-start gap-3 shadow-none">
        <p className="text-body text-[var(--color-error-text)]">{message}</p>
        <Button type="button" size="sm" color="secondary" onPress={onRetry}>
          Retry
        </Button>
      </section>
    </AdminFrame>
  );
}

export function IqAdmin({ readOnly = false }: { readOnly?: boolean }) {
  const [reasons, setReasons] = useState<Partial<Record<number, string>>>({});
  const [submittingIds, setSubmittingIds] = useState<ReadonlySet<number>>(() => new Set<number>());
  const [actionError, setActionError] = useState<string | null>(null);
  const [iqOffOverride, setIqOffOverride] = useState<{ reason?: string } | null>(null);
  const [notFoundOverride, setNotFoundOverride] = useState(false);

  const loadStops = useCallback(async (): Promise<StopsLoad | null> => {
    if (readOnly) return null;
    try {
      return { ok: true, data: await getStops() };
    } catch (error: unknown) {
      if (isFailure(error)) return { ok: false, failure: error };
      throw error;
    }
  }, [readOnly]);
  const resource = useResource(loadStops);
  const loaded = resource.value;

  async function handleClear(id: number) {
    const reason = (reasons[id] ?? "").trim();
    if (!reason || submittingIds.has(id)) return;
    setSubmittingIds((prev) => new Set(prev).add(id));
    setActionError(null);
    try {
      await clearStop(id, reason);
      setReasons((prev) => ({ ...prev, [id]: "" }));
      resource.retry();
    } catch (error: unknown) {
      if (isFailure(error)) {
        if (error.error === "iq_unavailable") {
          setIqOffOverride({ reason: error.reason });
          return;
        }
        if (isPageMissingFailure(error)) {
          setNotFoundOverride(true);
          return;
        }
        setActionError(error.message);
      } else {
        console.warn("Failed to clear IQ stop", error);
        setActionError("Could not clear the stop.");
      }
    } finally {
      setSubmittingIds((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
    }
  }

  if (readOnly || notFoundOverride) return <PageNotFound readOnly={readOnly} />;
  if (iqOffOverride !== null) return <IqOffState reason={iqOffOverride.reason} />;
  if (resource.error) return <LoadErrorState message={resource.error} onRetry={resource.retry} />;
  if (!loaded) {
    return (
      <div
        role="status"
        aria-label="Loading IQ administration"
        className="cs-ops-page mx-auto w-full max-w-5xl"
      >
        <Skeleton lines={4} />
      </div>
    );
  }
  if (!loaded.ok) {
    if (loaded.failure.error === "iq_unavailable") {
      return <IqOffState reason={loaded.failure.reason} />;
    }
    if (isPageMissingFailure(loaded.failure)) return <PageNotFound readOnly={readOnly} />;
    return <LoadErrorState message={loaded.failure.message} onRetry={resource.retry} />;
  }

  const stops = loaded.data.stops;
  return (
    <AdminFrame>
      {actionError !== null && (
        <div role="alert" className="cs-ops-card shadow-none">
          <p className="text-small text-[var(--color-error-text)]">{actionError}</p>
        </div>
      )}
      <section aria-labelledby="iq-stops-title" className="cs-ops-card">
        <h2 id="iq-stops-title" className="mb-3 text-h4 font-semibold text-[var(--cs-ink)]">
          Stops
        </h2>
        {stops.length === 0 ? (
          <p className="text-body text-[var(--cs-ink-secondary)]">No active stops.</p>
        ) : (
          <div className="overflow-x-auto">
            <table
              aria-labelledby="iq-stops-title"
              className="w-full border-collapse text-left text-small"
            >
              <thead>
                <tr className={HEADER_ROW}>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Analyst
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Cause
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Month
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Opened
                  </th>
                  <th scope="col" className="py-2 pl-3 font-medium">
                    Action
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--cs-border)]">
                {stops.map((row) => {
                  const reason = reasons[row.id] ?? "";
                  const period = row.month ?? row.at;
                  const label = `Reason to clear stop for ${row.account.name} (${period})`;
                  return (
                    <tr key={row.id} className="align-middle">
                      <td className="py-2.5 pr-3 font-medium text-[var(--cs-ink)]">
                        {row.account.name}
                      </td>
                      <td className="px-3 py-2.5 text-[var(--cs-ink)]">{row.cause}</td>
                      <td className="px-3 py-2.5 tabular-nums text-[var(--cs-ink-secondary)]">
                        {row.month ?? "—"}
                      </td>
                      <td className="px-3 py-2.5 tabular-nums text-[var(--cs-ink-secondary)]">
                        <time dateTime={row.at}>{row.at}</time>
                      </td>
                      <td className="py-2.5 pl-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            type="text"
                            value={reason}
                            aria-label={label}
                            placeholder="Reason to clear"
                            onChange={(event) => {
                              const value = event.target.value;
                              setReasons((prev) => ({ ...prev, [row.id]: value }));
                            }}
                            className={FIELD}
                          />
                          <Button
                            type="button"
                            size="sm"
                            color="secondary"
                            isDisabled={reason.trim() === "" || submittingIds.has(row.id)}
                            onPress={() => {
                              void handleClear(row.id);
                            }}
                          >
                            Clear
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <McpServers readOnly={readOnly} />
    </AdminFrame>
  );
}
