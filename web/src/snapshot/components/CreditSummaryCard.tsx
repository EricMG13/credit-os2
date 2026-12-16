// Strengths beside weaknesses, then recent performance, each passage as the module wrote it.
import { MinusCircle, PlusCircle } from "@untitledui/icons";
import type { SnapshotPayload } from "../types";
import { orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

const SIDES = [
  { key: "strengths", title: "Strengths", Icon: PlusCircle, tone: "text-action" },
  { key: "weaknesses", title: "Weaknesses", Icon: MinusCircle, tone: "text-pastel-red-ink" },
] as const;

function Passage({
  value,
  traceId,
  label,
}: {
  value: string | null;
  traceId: string;
  label: string;
}) {
  return (
    <div className="flex items-start justify-between gap-2 border-t border-border-hairline py-2">
      <p className="text-sm text-text-primary">{orDash(value)}</p>
      <TraceButton traceId={traceId} label={label} />
    </div>
  );
}

export function CreditSummaryCard({ narrative }: { narrative: SnapshotPayload["narrative"] }) {
  return (
    <Panel title="Credit summary">
      <div className="grid gap-x-6 md:grid-cols-2">
        {SIDES.map(({ key, title, Icon, tone }) => (
          <div key={key}>
            <h3 className={`flex items-center gap-1.5 pb-1 text-sm font-medium ${tone}`}>
              <Icon className="h-4 w-4" aria-hidden="true" />
              {title}
            </h3>
            {narrative.creditSummary[key].map((item, index) => (
              <Passage
                key={index}
                value={item.value}
                traceId={item.traceId}
                label={`${title} ${String(index + 1)}`}
              />
            ))}
          </div>
        ))}
      </div>
      <h3 className="pt-3 pb-1 text-sm font-medium text-text-primary">Recent performance</h3>
      <Passage {...narrative.recentPerformance} label="Recent performance" />
    </Panel>
  );
}
