import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { RequestError } from "../../connected/api";
import AdminTabFrame from "../AdminTabFrame";
import { isMissingHealthEndpoint, overviewHealthApi } from "./overviewHealthApi";
import type { K12HealthSummary, OverviewHealth } from "./overviewHealthApi";

const BADGES = {
  healthy: { label: "Healthy", tone: "bg-pastel-green-fill text-pastel-green-ink" },
  degraded: { label: "Degraded", tone: "bg-pastel-amber-fill text-pastel-amber-ink" },
  unavailable: { label: "Unavailable", tone: "bg-pastel-red-fill text-pastel-red-ink" },
  not_configured: { label: "Not configured", tone: "bg-pastel-grey-fill text-pastel-grey-ink" },
  not_reported: { label: "Not reported", tone: "bg-pastel-grey-fill text-pastel-grey-ink" },
};

const INTEGRITY_BADGES = {
  healthy: { label: "Healthy", tone: "bg-pastel-blue-fill text-pastel-blue-ink" },
  degraded: BADGES.degraded,
  unhealthy: { label: "Unhealthy", tone: BADGES.unavailable.tone },
};

const MISSING_ENDPOINT = {
  overview: "Overview details are unavailable.",
  maintenance: "Maintenance checks are unavailable.",
};

type HealthState =
  | { status: "idle" | "loading" }
  | { status: "loaded"; health: OverviewHealth }
  | { status: "error"; message: string };

const ACTION_LABELS = {
  idle: "Load health status",
  loading: "Loading…",
  loaded: "Refresh health",
  error: "Retry",
};

function errorMessage(error: unknown): string {
  if (error instanceof RequestError && (error.status === 401 || error.status === 403)) {
    return "Sign in as an admin to load health status.";
  }
  if (isMissingHealthEndpoint(error)) return "Health status is unavailable on this service.";
  return "The service could not load health status.";
}

function IntegritySummary({ health }: { health: K12HealthSummary }) {
  const { status, authorityComplete, authorityRevision } = health;
  const badge = INTEGRITY_BADGES[status];
  const authorityLabel =
    authorityComplete === undefined
      ? "Not reported"
      : authorityComplete
        ? "Complete"
        : "Incomplete";
  const findings = [
    ...health.schemaMismatches.map(({ store, reason }) => `Schema · ${store} — ${reason}`),
    ...health.missingEditions.map(
      ({ revisionId, reason }) => `Edition · ${revisionId} — ${reason}`,
    ),
    ...health.ftsLag.map(({ index, reason }) => `Search index · ${index} — ${reason}`),
    ...health.pendingMarkers.map(({ store, kind, count, reason }) =>
      count === null
        ? `Pending marker check · ${store} — ${kind}${reason ? ` (${reason})` : ""}`
        : `Pending markers · ${store} — ${kind} (${String(count)})`,
    ),
  ];

  return (
    <>
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
        <span className={`rounded-ds-xs px-2 py-1 text-caption font-medium ${badge.tone}`}>
          {badge.label}
        </span>
        <p className="text-small wrap-anywhere text-text-primary">
          Authority reconciliation: {authorityLabel}
          {authorityRevision ? (
            <>
              {" "}
              · Revision <code>{authorityRevision}</code>
            </>
          ) : null}
        </p>
      </div>
      {(status !== "healthy" || findings.length > 0) && (
        <div
          role="group"
          aria-label="Integrity warnings"
          className="grid gap-2 rounded-ds-sm border border-warning-edge bg-warning-fill p-3"
        >
          <p className="text-small font-semibold text-warning-text">
            Integrity checks need attention
          </p>
          {findings.length > 0 && (
            <ul className="grid gap-1 text-small wrap-anywhere text-text-primary">
              {findings.map((finding, index) => (
                <li key={index}>{finding}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

function HealthDetails({ health }: { health: OverviewHealth }) {
  const { stores, attention, release, missingEndpoint, k12Health } = health;
  const healthy = stores.filter(({ status }) => status === "healthy").length;
  const hasChecks = stores.some(({ status }) => status !== "not_reported");
  const storeCount = hasChecks ? `${String(healthy)} / ${String(stores.length)}` : "—";
  const metrics = [
    { label: "Stores healthy", value: storeCount },
    { label: "Release profile", value: release.profile ?? "—" },
    { label: "Attention items", value: hasChecks ? attention.length : "—" },
  ];

  return (
    <>
      {attention.length > 0 && (
        <div
          role="group"
          aria-label="Needs attention"
          className="grid gap-2 rounded-ds-sm border border-warning-edge bg-warning-fill p-3"
        >
          <h4 className="text-small font-semibold text-warning-text">Needs attention</h4>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-small text-text-primary">
            {attention.map(({ name, status }) => (
              <li key={name}>
                <code>{name}</code>: {BADGES[status].label}
              </li>
            ))}
          </ul>
        </div>
      )}

      {missingEndpoint && (
        <p className="max-w-[74ch] text-small text-text-small-strong">
          {MISSING_ENDPOINT[missingEndpoint]}
        </p>
      )}

      <dl className="grid gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle p-3 sm:grid-cols-3">
        {metrics.map(({ label, value }) => (
          <div className="min-w-0" key={label}>
            <dt className="text-caption text-text-small-strong">{label}</dt>
            <dd className="text-body font-semibold wrap-anywhere text-text-primary tabular-nums">
              {value}
            </dd>
          </div>
        ))}
      </dl>

      <section
        aria-label="Integrity and authority"
        className="grid min-w-0 gap-2 rounded-ds-sm border border-border-hairline p-3"
      >
        <h4 className="text-small font-semibold text-text-primary">Integrity and authority</h4>
        {k12Health ? (
          <IntegritySummary health={k12Health} />
        ) : (
          <p className="text-small text-text-small-strong">Unknown — not reported by server</p>
        )}
      </section>

      <div className="grid gap-2">
        <h4 className="text-small font-semibold text-text-primary">SQLite stores</h4>
        <ul aria-label="SQLite stores" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {stores.map(({ name, status }) => (
            <li
              key={name}
              className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-ds-sm border border-border-hairline px-3 py-2"
            >
              <code className="text-caption wrap-anywhere text-text-primary">{name}</code>
              <span
                className={`rounded-ds-xs px-2 py-1 text-caption font-medium ${BADGES[status].tone}`}
              >
                {BADGES[status].label}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <section
        aria-label="Release details"
        className="grid gap-2 rounded-ds-sm border border-border-hairline p-3"
      >
        <h4 className="text-small font-semibold text-text-primary">Release details</h4>
        <dl className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            <dt className="text-caption text-text-small-strong">Commit</dt>
            <dd className="text-small wrap-anywhere text-text-primary">
              {release.commit ? <code>{release.commit}</code> : "Unavailable"}
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-caption text-text-small-strong">Deployment profile</dt>
            <dd className="text-small wrap-anywhere text-text-primary">
              {release.profile ?? "Unavailable"}
            </dd>
          </div>
        </dl>
      </section>
    </>
  );
}

export default function OverviewHealthTab({ children }: { children: ReactNode }) {
  const [state, setState] = useState<HealthState>({ status: "idle" });
  const inFlight = useRef(false);
  const mounted = useRef(true);
  const loading = state.status === "loading";

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function loadHealth() {
    if (inFlight.current) return;
    inFlight.current = true;
    setState({ status: "loading" });

    try {
      const health = await overviewHealthApi.load();
      if (!mounted.current) return;
      setState(
        health
          ? { status: "loaded", health }
          : { status: "error", message: "Health status is unavailable on this service." },
      );
    } catch (error) {
      if (mounted.current) setState({ status: "error", message: errorMessage(error) });
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <AdminTabFrame
      title="Overview and health"
      description="Check service availability and run preparation access."
    >
      <section className="cs-ops-card grid gap-4" aria-label="Service health">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-h4 font-semibold text-text-primary">Service health</h3>
          <Button
            size="sm"
            color="action-subtle"
            className="min-h-8 min-w-8"
            isDisabled={loading}
            onPress={() => {
              void loadHealth();
            }}
          >
            {ACTION_LABELS[state.status]}
          </Button>
        </div>

        <p role="status" className="sr-only">
          {loading && "Loading health status…"}
          {state.status === "loaded" &&
            (state.health.attention.length > 0
              ? "Health status updated. Some stores need attention."
              : "Health status updated.")}
        </p>
        {loading && <Skeleton lines={3} />}
        {state.status === "error" && (
          <p
            role="alert"
            className="max-w-[74ch] rounded-ds-sm border border-error-edge bg-error-fill p-3 text-small text-error-text"
          >
            {state.message}
          </p>
        )}
        {state.status === "loaded" && <HealthDetails health={state.health} />}
      </section>
      {children}
    </AdminTabFrame>
  );
}
