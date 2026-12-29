import { useCallback, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import {
  loadAnalystDataSources,
  loadAnalystObservation,
  SOURCE_RIGHTS,
} from "../admin/tabs/dataSourcesApi";
import { useResource } from "../connected/useResource";

export function DataSourcePicker() {
  const { value, error } = useResource(loadAnalystDataSources);
  return (
    <section
      aria-label="Data sources"
      className="grid max-h-80 gap-3 overflow-y-auto border-t border-border-hairline bg-surface-card px-4 py-3 text-small"
    >
      {error ? (
        <p role="alert" className="text-error-text">
          Data sources could not be loaded.
        </p>
      ) : !value ? (
        <p role="status">Loading data sources…</p>
      ) : value.length === 0 ? (
        <p>No data sources are available.</p>
      ) : (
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
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap gap-1">
                {SOURCE_RIGHTS.map((right) => (
                  <Badge
                    key={right}
                    size="sm"
                    color={source.rights[right] ? "brand" : "gray"}
                    className="capitalize"
                  >
                    {right.replaceAll("_", " ")} · {source.rights[right] ? "Allowed" : "Denied"}
                  </Badge>
                ))}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function DataSourcesWorkspace() {
  const [open, setOpen] = useState(false);
  return (
    <div className="grid min-h-full content-start bg-surface-subtle">
      <header className="flex items-center justify-between gap-3 border-b border-border-hairline bg-surface-card px-4 py-3">
        <div className="grid gap-0.5">
          <h1 className="font-display text-h3 text-text-primary">Research data sources</h1>
          <p className="text-small text-text-secondary">
            Inspect approved sources, field definitions, and live access rights.
          </p>
        </div>
        <Button
          size="sm"
          color="secondary"
          aria-expanded={open}
          onPress={() => {
            setOpen((value) => !value);
          }}
        >
          Data sources
        </Button>
      </header>
      {open && <DataSourcePicker />}
    </div>
  );
}

export function DataSourceObservation({ source, obs }: { source: string; obs: string }) {
  const { value, error } = useResource(
    useCallback((signal) => loadAnalystObservation(source, obs, signal), [source, obs]),
  );
  const raw = value?.valueText
    ? [value.currency, value.valueText, value.scale, value.unit].filter(Boolean).join(" ")
    : "–";
  return (
    <section className="mx-auto mt-24 w-full max-w-md px-4">
      <div className="grid gap-3 rounded-xl border border-border-subtle bg-surface-card p-8">
        {value ? (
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
        )}
        <a className="text-text-link" href="/iq">
          Open research workspace
        </a>
      </div>
    </section>
  );
}
