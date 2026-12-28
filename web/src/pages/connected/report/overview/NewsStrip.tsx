import { Announcement02, ArrowRight } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import { evidencePath, type PublishedRun } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { PublishedSource } from "../PublishedTrace";
import { buildNewsModel, directionBadgeColor, overviewNewsEvents } from "../newsModel";
import { Tile } from "./Tile";

export function NewsStrip({ run, view }: { run: PublishedRun; view: ReportView }) {
  const model = buildNewsModel(run, view);
  if (!model) return null;
  const events = overviewNewsEvents(model);
  if (events.length === 0) return null;

  return (
    <Tile
      span={12}
      head="small"
      label="Issuer news"
      title={
        <span className="flex flex-wrap items-center gap-2">
          <Announcement02 aria-hidden="true" className="size-4 text-text-small-strong" />
          <span>Issuer news</span>
          {model.windowLabel && (
            <Badge size="sm" color="brand">
              {model.windowLabel}
            </Badge>
          )}
          {model.frozenDate && (
            <span className="text-caption font-normal text-text-small-strong">
              Frozen as of {model.frozenDate}
            </span>
          )}
        </span>
      }
      kicker={
        <Button
          href="#news"
          color="link-gray"
          size="sm"
          iconTrailing={ArrowRight}
          className="min-h-8 max-[480px]:min-h-11"
        >
          View all in News
        </Button>
      }
    >
      <ul
        aria-label="Frozen issuer news highlights"
        className="grid grid-cols-1 gap-3 md:grid-cols-3"
      >
        {events.map((item) => {
          const traceName = `${item.event} on ${item.dateLabel}`;
          return (
            <li
              data-trace-item
              key={item.line}
              className={`${TRACE_HOST} flex min-w-0 flex-col justify-between gap-2 rounded-ds-sm border border-border-hairline bg-surface-card p-3`}
            >
              <div className="grid min-w-0 gap-2">
                <div className="flex items-start justify-between gap-2">
                  <span className="cs-num font-mono text-caption font-medium text-text-small-strong tabular-nums">
                    {item.dateLabel}
                  </span>
                  <PublishedSource
                    href={evidencePath(run.folder, model.entry, item.line)}
                    name={traceName}
                    linkLabel={`Source for ${traceName}`}
                  >
                    View source
                  </PublishedSource>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge size="sm" color="gray">
                    {item.pillar}
                  </Badge>
                  <Badge size="sm" color={directionBadgeColor(item.direction)}>
                    {item.direction}
                  </Badge>
                </div>
                <p className="text-small font-medium text-pretty text-text-primary">{item.event}</p>
              </div>
            </li>
          );
        })}
      </ul>
    </Tile>
  );
}
