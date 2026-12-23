import { useId, useMemo, useState } from "react";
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
