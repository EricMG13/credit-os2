import { CapitalTimeline } from "@/components/timeline/CapitalTimeline";
import { MissingValue } from "@/components/gap/MissingValue";
import { periodLabel } from "@/utils/periodLabel";
import type { OutputEntry } from "../../publishedReport";
import { businessCapital } from "./businessCapital";
import { LeadFigure, LeadGap, Trace, type LeadTable } from "./parts";
import { type Lane } from "./read";

type Href = (line?: number) => string;
type Ready = Extract<Lane, { state: "ready" }>;
type Capital = NonNullable<ReturnType<typeof businessCapital>>;
const TITLE = "Capital allocation";

function eventTable(lane: Ready, href: Href): LeadTable {
  const placed = lane.events.map((event) => ({
    label: event.date,
    cells: [event.event, event.status, event.published, event.relevance].map(
      (cell) => cell || null,
    ),
    end: <Trace href={href(event.line)} name={event.event} />,
  }));
  return {
    head: ["Date", "Event", "Status", "Published", "Credit relevance"],
    rows: [
      ...placed,
      ...lane.unplaced.map((event) => ({
        label: event.date,
        cells: [event.event, "Date could not be placed", null, null],
        end: <Trace href={href(event.line)} name={event.event} />,
      })),
    ],
    endHeading: "Source",
  };
}

function CapitalFigures({ data, href }: { data: Capital | null; href: Href }) {
  if (!data) return <MissingValue subject={TITLE} reason="No report cutoff date was stated." />;
  const earlier = data.earlier[0];
  const earlierLabel =
    earlier &&
    (data.earlier.length === 1
      ? `${periodLabel(earlier.date)} · ${earlier.event}`
      : `${String(data.earlier.length)} earlier events · see Table`);
  return (
    <div className="grid min-w-0 gap-5">
      {data.recent.length || data.earlier.length ? (
        <section aria-label="24-month capital timeline" className="pr-2">
          <p className="sr-only">{`24-month window from ${data.start.label} to ${data.end.label}.`}</p>
          <CapitalTimeline
            start={data.start}
            end={data.end}
            earlier={earlierLabel}
            events={data.recent}
            scaleAmounts={new Set(data.recent.map(({ reading }) => reading.currency)).size <= 1}
            source={(line, name) => <Trace href={href(line)} name={name} />}
          />
        </section>
      ) : (
        <MissingValue
          subject="24-month capital timeline"
          reason="No dated capital events with amounts were stated."
        />
      )}
      <section aria-label="LTM capital allocation" className="@container">
        <h4 className="text-small font-medium text-text-primary">{`LTM to ${periodLabel(data.end.date)} · recorded amounts`}</h4>
        <dl className="mt-2 grid gap-1 border-y border-border-hairline py-2 @[35rem]:grid-cols-3 @[35rem]:gap-2">
          {data.totals.map(({ label, total, incomplete }) => (
            <div
              key={label}
              className="flex min-w-0 items-center justify-between gap-2 pr-1 text-small @[35rem]:px-2"
            >
              <dt>{label}</dt>
              <dd className="flex items-center gap-1 tabular-nums">
                {total ? (
                  <>
                    <strong>{total.display}</strong>
                    <Trace href={href(total.line)} name={`LTM ${label.toLowerCase()}`} />
                  </>
                ) : (
                  <MissingValue
                    subject={`LTM ${label.toLowerCase()}`}
                    reason={
                      incomplete
                        ? "An event that is or may be in these twelve months cannot be added to a total. See Table."
                        : "No comparable recorded total is available."
                    }
                  />
                )}
              </dd>
            </div>
          ))}
        </dl>
      </section>
      {data.afterCutoff.length > 0 && (
        <section aria-label="After the report cutoff">
          <h4 className="text-small font-medium text-text-primary">After the report cutoff</h4>
          <ul className="mt-1 grid gap-2 text-small md:grid-cols-2">
            {data.afterCutoff.map((event) => (
              <li
                key={event.line}
                className="flex items-center justify-between gap-2 border-t border-border-hairline py-1"
              >
                <span>{`${event.name} · ${event.display} · ${event.dateLabel}`}</span>
                <Trace href={href(event.line)} name={event.name} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export function BusinessCapitalTimeline({
  lane,
  entry,
  asOf,
  href,
}: {
  lane: Lane;
  entry: OutputEntry;
  asOf: string | null;
  href: Href;
}) {
  const trace = <Trace href={href(lane.line)} name={TITLE} />;
  if (lane.state !== "ready")
    return <LeadGap span={12} label={TITLE} title={TITLE} reason={lane.reason} trace={trace} />;
  return (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      trace={trace}
      table={eventTable(lane, href)}
      figure={
        <CapitalFigures
          data={businessCapital(entry, lane.events, asOf, lane.unplaced)}
          href={href}
        />
      }
    />
  );
}
