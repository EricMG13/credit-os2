import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import {
  loadAnalystDataSources,
  loadAnalystObservation,
  SOURCE_RIGHTS,
  type SourceRights,
} from "../admin/tabs/dataSourcesApi";
import { useResource } from "../connected/useResource";

function useRevalidationRevision() {
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const revalidate = () => {
      setRevision((current) => current + 1);
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") revalidate();
    };
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);
  return revision;
}

function RightsBadges({ rights }: { rights: SourceRights }) {
  return (
    <div className="flex flex-wrap gap-1">
      {SOURCE_RIGHTS.map((right) => (
        <Badge
          key={right}
          size="sm"
          color={rights[right] ? "brand" : "gray"}
          className="capitalize"
        >
          {right.replaceAll("_", " ")} · {rights[right] ? "Allowed" : "Denied"}
        </Badge>
      ))}
    </div>
  );
}

export function DataSourcePicker({ viewerId }: { viewerId?: number }) {
  const revision = useRevalidationRevision();
  return (
    <div
      role="region"
      aria-label="Data sources"
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Keyboard scrolling.
      tabIndex={0}
      className={
        "grid max-h-80 gap-3 overflow-y-auto border-t border-border-hairline bg-surface-card " +
        "px-4 py-3 text-small outline-focus-ring focus-visible:outline-2 " +
        "focus-visible:-outline-offset-2"
      }
    >
      <PickerContent key={`${viewerId ?? ""}:${revision}`} />
    </div>
  );
}

function PickerContent() {
  const { value, error } = useResource(loadAnalystDataSources);
  if (error)
    return (
      <p role="alert" className="text-error-text">
        Data sources could not be loaded.
      </p>
    );
  if (!value) return <p role="status">Loading data sources…</p>;
  if (value.length === 0) return <p>No data sources are available.</p>;

  return (
    <ul className="grid gap-3 divide-y divide-border-hairline">
      {value.map((source) => (
        <li key={source.connectorId} className="grid gap-2 wrap-anywhere pb-3 last:pb-0">
          <h2 className="font-semibold text-text-primary">{source.displayName}</h2>
          <p className="text-text-secondary">
            {source.sourceClass.replaceAll("_", " ")} · {source.freshness}
          </p>
          <p className="text-text-secondary">
            Coverage <span>{source.coverage.join(", ") || "–"}</span> · Cutoff policy{" "}
            <span>{source.cutoffPolicy.replaceAll("_", " ")}</span>
          </p>
          <ul className="grid gap-1 text-text-secondary">
            {source.fields.map((field) => (
              <li key={field.fieldId}>
                <strong>{field.label}</strong> · {field.unit}
                {field.limitations && <p>{field.limitations}</p>}
                {field.rights && <RightsBadges rights={field.rights} />}
              </li>
            ))}
          </ul>
          {source.fields.some((field) => field.rights) && (
            <p className="font-semibold text-text-secondary">Connector defaults</p>
          )}
          <RightsBadges rights={source.rights} />
        </li>
      ))}
    </ul>
  );
}

type ObservationRef = { source: string; obs: string };

export function DataSourceObservation(observation: ObservationRef) {
  const revision = useRevalidationRevision();
  return (
    <section className="mx-auto mt-24 w-full max-w-md px-4">
      <div className="grid gap-3 rounded-xl border border-border-subtle bg-surface-card p-8">
        <ObservationContent key={revision} {...observation} />
        <a className="text-text-link" href="/iq">
          Open research workspace
        </a>
      </div>
    </section>
  );
}

function ObservationContent({ source, obs }: ObservationRef) {
  const { value, error } = useResource(
    useCallback((signal) => loadAnalystObservation(source, obs, signal), [source, obs]),
  );
  const raw = value?.valueText
    ? [value.currency, value.valueText, value.scale === "1" ? "" : value.scale, value.unit]
        .filter(Boolean)
        .join(" ")
    : "–";
  return value && !error ? (
    <>
      <h1 className="font-display text-h2">Observation</h1>
      <p className="tabular-nums">{value.displayText || raw}</p>
      <p className="text-text-secondary">
        {value.period} · {value.status}
      </p>
      <p>{value.definition}</p>
      {value.limitations && <p className="text-text-secondary">{value.limitations}</p>}
    </>
  ) : (
    <div role="status" className="grid justify-items-center gap-3 text-center">
      {error && <h1 className="font-display text-h2">Unavailable</h1>}
      <p>{error ? "This item is unavailable." : "Loading observation…"}</p>
    </div>
  );
}
