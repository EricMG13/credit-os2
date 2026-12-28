import { Fragment, useId, useMemo, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { EvidenceBreakdownCard } from "./EvidenceBreakdownCard";
import type { EvidenceBreakdown } from "./EvidenceBreakdownCard";
import type { ToolEventGroup, ToolTimelineProps } from "./workbenchTypes";

const TOOL_NAMES = new Map([
  ["run_findings", "Read findings"],
  ["run_figures", "Check figures"],
  ["find_issuer", "Find issuer"],
  ["read_attached_file", "Read attached file"],
]);
const STATUS = {
  running: "Running",
  ok: "Complete",
  failed: "Failed",
  refused: "Refused",
  capped: "Limit reached",
  interrupted: "Interrupted",
};
const TOOL_SEPARATOR = /_+/g;
const LIST = "mx-3 mb-2 space-y-2 border-s border-border-subtle ps-3 text-caption";
const DIMENSION_LABELS = [
  ["period", "Period"],
  ["event", "Event"],
  ["eventDate", "Event date"],
  ["termsVersion", "Terms version"],
  ["instrument", "Instrument"],
] as const;

export type GrillAnswerBinding = {
  stepNumber: number;
  topicLabel?: string | null;
  dimensions?: unknown;
};

function isDimensionRecord(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function checkedDimensions(dimensions: unknown) {
  if (!isDimensionRecord(dimensions)) return [];
  return DIMENSION_LABELS.flatMap(([key, label]) => {
    const value = Object.hasOwn(dimensions, key) ? dimensions[key] : undefined;
    return typeof value === "string" && value.trim() ? [{ label, value }] : [];
  });
}

export function hasIssuerDimensions(dimensions: unknown): boolean {
  return isDimensionRecord(dimensions) && Object.values(dimensions).some(isDimensionRecord);
}

function CheckedEvidence({
  values,
  issuer,
}: {
  values: ReturnType<typeof checkedDimensions>;
  issuer?: string;
}) {
  return (
    <div className="grid gap-1">
      {issuer && <p className="wrap-anywhere font-medium">{issuer}</p>}
      <dl
        aria-label={issuer ? `Checked evidence · ${issuer}` : "Checked evidence"}
        className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1"
      >
        {values.map(({ label, value }) => (
          <Fragment key={label}>
            <dt className="text-text-small-strong">{label}</dt>
            <dd className="wrap-anywhere">{value}</dd>
          </Fragment>
        ))}
      </dl>
    </div>
  );
}

export function GrillStepDetails({
  stepNumber,
  topicLabel,
  dimensions,
  issuerNames,
}: GrillAnswerBinding & { issuerNames?: Readonly<Record<string, string>> }) {
  const checked = checkedDimensions(dimensions);
  const groups =
    !checked.length && isDimensionRecord(dimensions)
      ? Object.entries(dimensions).flatMap(([key, scope]) => {
          const values = checkedDimensions(scope);
          return values.length ? [{ key, values }] : [];
        })
      : [];
  return (
    <div className="grid gap-2 rounded-lg border border-border-subtle bg-surface-subtle p-2 text-caption">
      <div className="flex flex-wrap items-center gap-2">
        <Badge size="sm" color="sky">
          Grill step answer
        </Badge>
        <span className="wrap-anywhere">
          {[`Step ${String(stepNumber)}`, topicLabel].filter(Boolean).join(" · ")}
        </span>
      </div>
      {checked.length > 0 && <CheckedEvidence values={checked} />}
      {groups.map(({ key, values }, index) => (
        <CheckedEvidence
          key={key}
          values={values}
          issuer={
            (issuerNames && Object.hasOwn(issuerNames, key) ? issuerNames[key] : undefined) ??
            `Issuer ${String(index + 1)}`
          }
        />
      ))}
    </div>
  );
}

function groupTools(events: ToolTimelineProps["events"]): ToolEventGroup[] {
  const groups = new Map<string, ToolEventGroup>();
  for (const { seqKey, toolName, phase, outcome } of events) {
    const group: ToolEventGroup = groups.get(seqKey) ?? { seqKey, toolName, status: "running" };
    if (phase === "end" && outcome !== null) group.status = outcome;
    groups.set(seqKey, group);
  }
  return [...groups.values()];
}

function toolLabel(toolName: string): string {
  const label = toolName.replace(TOOL_SEPARATOR, " ");
  return TOOL_NAMES.get(toolName) ?? label.charAt(0).toUpperCase() + label.slice(1);
}

export function ToolTimeline({
  events,
  evidenceBreakdowns,
}: ToolTimelineProps & { evidenceBreakdowns?: Readonly<Record<string, EvidenceBreakdown>> }) {
  const tools = useMemo(() => groupTools(events), [events]);
  const id = useId();
  const running = tools.some((tool) => tool.status === "running");
  const [choice, setChoice] = useState<{ running: boolean; open: boolean }>();
  const open = choice?.running === running ? choice.open : running;
  if (!tools.length) return null;
  const summary = `Used ${String(tools.length)} ${tools.length === 1 ? "tool" : "tools"}`;
  return (
    <div className="self-start rounded-lg border border-[var(--cs-border)]">
      <Button
        size="sm"
        color="tertiary"
        aria-expanded={open}
        aria-controls={id}
        onPress={() => {
          setChoice({ running, open: !open });
        }}
      >
        {running && (
          <span
            aria-hidden="true"
            className="size-2 rounded-full bg-[var(--cs-accent)] motion-safe:animate-pulse"
          />
        )}
        <span aria-live="polite">{running ? "Tools running" : summary}</span>
        <span aria-hidden="true" className="ml-1">
          {open ? "▾" : "▸"}
        </span>
      </Button>
      <ol id={id} hidden={!open} className={LIST}>
        {tools.map(({ seqKey, toolName, status }) => {
          const breakdown =
            open && evidenceBreakdowns && Object.hasOwn(evidenceBreakdowns, seqKey)
              ? evidenceBreakdowns[seqKey]
              : undefined;
          return (
            <li key={seqKey} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-medium">{toolLabel(toolName)}</span>
              <span className="text-text-small-strong">{STATUS[status]}</span>
              {breakdown ? (
                <div className="mt-1 w-full min-w-0">
                  <EvidenceBreakdownCard breakdown={breakdown} />
                </div>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
