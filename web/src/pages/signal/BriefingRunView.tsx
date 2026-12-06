// Run status pill, lane badges, themes, citations, withheld/nothing-material views for Briefings.
import { LinkExternal01 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { Badge } from "@/components/base/badges/badges";
import { StatusBadge } from "@/components/status/StatusBadge";
import type { BriefingCitation, BriefingRun, BriefingTheme } from "./briefingsApi";
import { FOCUS } from "./parts/classes";

const LANE_LABELS: Record<string, string> = {
  archive: "Archive",
  vendor_email: "Vendor email",
  web_search: "Web search",
};

export function RunStatusPill({ status, withheld }: { status: string; withheld: boolean }) {
  if (withheld || status === "withheld_source_revoked") {
    return <Badge color="warning">Withheld</Badge>;
  }
  if (status === "completed") return <StatusBadge set="Run states" state="Finished" />;
  if (status === "queued") return <StatusBadge set="Run states" state="Queued" />;
  if (status === "claimed") return <StatusBadge set="Run states" state="Running" />;
  if (status === "cancelled_auth_revoked") {
    return <Badge color="error">Cancelled (access revoked)</Badge>;
  }
  if (status.startsWith("failed")) return <StatusBadge set="Run states" state="Failed" />;
  return <Badge color="gray">{status}</Badge>;
}

function LanesStatusRow({ lanes }: { lanes: Record<string, string> | undefined }) {
  if (!lanes || Object.keys(lanes).length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Briefing lanes">
      {Object.entries(lanes).map(([lane, value]) => (
        <Badge
          key={lane}
          size="sm"
          color={value === "active" || value === "searched" ? "brand" : "gray"}
        >
          {LANE_LABELS[lane] ?? lane.replace(/_/g, " ")}: {value}
        </Badge>
      ))}
    </div>
  );
}

function safeHttpsUrl(value: unknown): string | null {
  return typeof value === "string" && /^https:\/\//i.test(value) ? value : null;
}

function safeWebUrl(value: unknown): string | null {
  return typeof value === "string" && /^https?:\/\//i.test(value) ? value : null;
}

function CitationRow({ citation }: { citation: BriefingCitation }) {
  const title = citation.title ?? citation.headline ?? "Untitled story";
  const isVendor = citation.kind === "vendor_email";
  const displayOnlyUrl = isVendor ? safeHttpsUrl(citation.display_only_url) : null;
  const webUrl = isVendor
    ? displayOnlyUrl
    : (safeWebUrl(citation.link) ?? safeWebUrl(citation.url));

  return (
    <li className="flex flex-wrap items-center justify-between gap-2 rounded-ds-sm border border-border-hairline bg-surface-subtle px-3 py-2 text-small">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          {webUrl ? (
            <a
              href={webUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={`inline-flex items-center gap-1 rounded-ds-xs font-medium text-text-link hover:underline ${FOCUS}`}
            >
              <span>{title}</span>
              <LinkExternal01 className="size-3.5 shrink-0" aria-hidden="true" />
            </a>
          ) : (
            <span className="font-medium text-text-primary">{title}</span>
          )}
          {displayOnlyUrl !== null ? (
            <Badge size="sm" color="brand">
              Vendor login
            </Badge>
          ) : null}
        </div>
        {citation.source || citation.published_at ? (
          <p className="mt-0.5 text-caption text-text-tertiary">
            {citation.source ?? ""}
            {citation.source && citation.published_at ? " · " : ""}
            {citation.published_at ? (
              <span className="font-mono tabular-nums">{citation.published_at}</span>
            ) : null}
          </p>
        ) : null}
      </div>
    </li>
  );
}

function ThemeList({ themes }: { themes: BriefingTheme[] }) {
  if (themes.length === 0) return null;
  return (
    <div>
      <h3 className="text-h4 font-medium text-text-primary">Themes</h3>
      <ul className="mt-2 flex flex-col gap-2">
        {themes.map((theme, index) => {
          if (typeof theme === "string") {
            return (
              <li
                key={index}
                className="rounded-ds-sm border border-border-hairline px-3 py-2 text-small text-text-secondary"
              >
                {theme}
              </li>
            );
          }
          return (
            <li
              key={index}
              className="rounded-ds-sm border border-border-hairline px-3 py-2.5 text-small"
            >
              {theme.title ? <p className="font-medium text-text-primary">{theme.title}</p> : null}
              {theme.summary ? <p className="mt-1 text-text-secondary">{theme.summary}</p> : null}
              {theme.bullets && theme.bullets.length > 0 ? (
                <ul className="mt-1.5 list-disc pl-5 text-text-secondary">
                  {theme.bullets.map((bullet, bIdx) => (
                    <li key={bIdx}>{bullet}</li>
                  ))}
                </ul>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function RunDetailBody({ run }: { run: BriefingRun }) {
  const result = run.result;
  if (run.withheld || run.status === "withheld_source_revoked") {
    return (
      <Alert
        tone="warning"
        title={
          result?.notice ??
          "Withheld: a source used in this briefing is no longer available or permitted."
        }
      />
    );
  }
  if (run.status === "cancelled_auth_revoked") {
    return (
      <Alert
        tone="error"
        title="This briefing run was cancelled because scope authorization was revoked."
      />
    );
  }
  if (run.status.startsWith("failed")) {
    return (
      <Alert
        tone="error"
        title={`Briefing run failed${run.error_code ? ` (${run.error_code})` : ""}.`}
      />
    );
  }
  if (!result) {
    return (
      <p className="text-small text-text-secondary">
        {run.status === "queued" || run.status === "claimed"
          ? "This briefing run is queued for execution. Refresh to check progress."
          : "No briefing output recorded for this run yet."}
      </p>
    );
  }
  if (result.nothing_material === true) {
    const emptySummary = result.summary ?? result.executive_summary ?? null;
    return (
      <div className="flex flex-col gap-4">
        <LanesStatusRow lanes={result.lanes_status} />
        <EmptyState className="py-8">
          <EmptyState.Header>
            <EmptyState.FeaturedIcon />
          </EmptyState.Header>
          <EmptyState.Content>
            <EmptyState.Title as="h3">Nothing material</EmptyState.Title>
            <EmptyState.Description>
              {emptySummary ??
                "No material credit developments were found for this scope and horizon."}
            </EmptyState.Description>
          </EmptyState.Content>
        </EmptyState>
      </div>
    );
  }
  const summary = result.executive_summary ?? result.summary ?? null;
  const themes = Array.isArray(result.themes) ? result.themes : [];
  const citations = Array.isArray(result.citations)
    ? result.citations
    : Array.isArray(result.cited_stories)
      ? result.cited_stories
      : [];

  return (
    <div className="flex flex-col gap-4">
      <LanesStatusRow lanes={result.lanes_status} />
      {result.headline ? (
        <h3 className="text-h4 font-medium text-text-primary">{result.headline}</h3>
      ) : null}
      {summary ? <p className="max-w-[72ch] text-body text-text-secondary">{summary}</p> : null}
      <ThemeList themes={themes} />
      {citations.length > 0 ? (
        <div>
          <h3 className="text-h4 font-medium text-text-primary">Cited stories</h3>
          <ul className="mt-2 flex flex-col gap-2">
            {citations.map((citation, index) => (
              <CitationRow
                key={String(citation.id ?? citation.story_id ?? index)}
                citation={citation}
              />
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
