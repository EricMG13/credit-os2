import { useContext } from "react";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { MissingMark } from "@/components/gap/MissingValue";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { TraceMetadata } from "@/pages/library/parts/TraceCitations";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { cx } from "@/utils/cx";
import { slotSections } from "./foundation/financialSlots";
import { LeadEvidence, LeadFrame } from "./kit/LeadFrame";
import { CardFigureTile, CardGapTile, LeadFigure, LeadGap, Trace } from "./parts";
import { drawsNothing, leadHref } from "./read";
import {
  readChangeScreen,
  readKeyFigures,
  readScreens,
  snapshotAmount,
  snapshotPeriod,
  type Figure,
  type KeyFigure,
  type Screen,
} from "./shortSnapshotData";
import type { Lead, LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

/*
 * CP-L10 short snapshot lead. Synthetic contract: built from src/deploy_vii/methods/cpl10.md (the
 * `Measure | Value | Period | Source` Key figures table) and bindings/cpl10.py; no CP-L10 handoff has
 * ever run on a real case, so this lead is unproven on a real run. The change screen is drawn only from
 * a table with Topic, Prior and Current columns (the contract names no others).
 *
 * Two periods of one measure a year apart are one figure, prior to current; any other pair of
 * periods is two figures, each with its own period and no change between them.
 */

const signed = (sign: -1 | 0 | 1, size: string) =>
  sign === 1 ? `+${size}` : sign === -1 ? `\u2212${size}` : size;

const amount = (figure: Figure) => (figure.kind === "gap" ? "–" : snapshotAmount(figure.text));

function FigureTrace({
  measure,
  figure,
  href,
}: {
  measure: string;
  figure: Figure;
  href: ReturnType<typeof leadHref>;
}) {
  return <Trace href={href(figure.line)} name={`${measure}, ${snapshotPeriod(figure.period)}`} />;
}

/** Label, value and change share row heights across the strip. */
function KeyFigureCell({ item, href }: { item: KeyFigure; href: ReturnType<typeof leadHref> }) {
  const { measure, current, prior, change } = item;
  const currentPeriod = snapshotPeriod(current.period);
  const priorPeriod = prior ? snapshotPeriod(prior.period) : "";
  const currentValue = amount(current);
  const priorValue = prior ? amount(prior) : "";
  const label = `${measure}, ${currentPeriod}`;
  return (
    <li
      data-figure={label}
      className="row-span-3 grid min-w-0 grid-rows-subgrid gap-y-1.5 border-t border-l border-border-hairline p-4 -mt-px -ml-px"
    >
      <p className="text-caption text-text-tertiary">{label}</p>
      <div className="flex min-w-0 items-center justify-between gap-1">
        <span className="text-h3 font-medium wrap-anywhere text-text-primary tabular-nums">
          {current.kind === "gap" ? <MissingMark /> : currentValue}
        </span>
        <FigureTrace measure={measure} figure={current} href={href} />
      </div>
      <div className="text-caption text-text-secondary">
        {change && (
          <span data-part="change">
            <DeltaBadge
              {...deltaBadgeProps({
                text: change.growth ? change.growth.inline : signed(change.sign, change.size),
                sign: change.sign,
                tone: change.tone,
              })}
            />
          </span>
        )}
        {prior && (
          <div className="flex flex-wrap items-center gap-1">
            <span>
              from {prior.kind === "gap" ? <MissingMark /> : priorValue} in {priorPeriod}
            </span>
            <FigureTrace measure={measure} figure={prior} href={href} />
          </div>
        )}
      </div>
    </li>
  );
}

function keyFiguresSlot(props: LeadProps): ModuleSlotContent | null {
  const read = readKeyFigures(props.entry);
  if (read.state === "gap") return read.absent ? null : gapSlot("Key figures", read.reason);
  const href = leadHref(props);
  return {
    sectionLines: slotSections(props.entry, [read.line]),
    indicator: read.figures.some(
      ({ current, prior }) => current.kind === "gap" || prior?.kind === "gap",
    )
      ? "gap"
      : undefined,
    presentation: "tile",
    content: (
      <LeadFigure
        span={12}
        label="Key figures"
        title="Key figures"
        className="cs-mod-card [grid-column:1/-1]"
        table={{
          head: ["Measure", "Period", "Value", "Earlier period", "Earlier value", "Change"],
          endHeading: "Sources",
          rows: read.figures.map(({ measure, current, prior, change }) => ({
            label: measure,
            cells: [
              snapshotPeriod(current.period) || "–",
              amount(current) || "–",
              (prior && snapshotPeriod(prior.period)) || "–",
              (prior && amount(prior)) || "–",
              change ? (change.growth?.grid ?? signed(change.sign, change.size)) : "–",
            ],
            end: (
              <div className="flex">
                <FigureTrace measure={measure} figure={current} href={href} />
                {prior && <FigureTrace measure={measure} figure={prior} href={href} />}
              </div>
            ),
          })),
        }}
        figure={
          <ul
            aria-label="Key figures"
            className="grid min-w-0 grid-cols-1 overflow-hidden sm:grid-cols-2 rounded-ds-lg border border-border-subtle bg-surface-card md:grid-cols-3 xl:grid-cols-4"
          >
            {read.figures.map((item) => (
              <KeyFigureCell key={item.current.line} item={item} href={href} />
            ))}
          </ul>
        }
      />
    ),
  };
}

function SnapshotGap({ title, reason }: { title: string; reason: string }) {
  const href = useContext(LeadEvidence);
  const published = useContext(TraceMetadata);
  return (
    <LeadGap
      span={12}
      label={title}
      title={title}
      reason={reason}
      trace={
        published ? (
          <LocalTrace
            trace={localTrace(title, { gaps: [reason] })}
            evidenceHref={href ?? undefined}
          />
        ) : undefined
      }
    />
  );
}

function gapSlot(title: string, reason: string): ModuleSlotContent {
  return {
    sectionLines: [],
    indicator: "gap",
    presentation: "tile",
    content: <SnapshotGap title={title} reason={reason} />,
  };
}

function changeScreenSlot(props: LeadProps): ModuleSlotContent | null {
  const read = readChangeScreen(props.entry);
  if (!read) return null;
  if (read.state === "gap") return gapSlot("Change screen", read.reason);
  const href = leadHref(props);
  return {
    sectionLines: slotSections(props.entry, [read.line]),
    presentation: "tile",
    content: (
      <LeadFigure
        span={12}
        label="Change screen"
        title="Change screen"
        className="cs-mod-card"
        table={{
          head: ["Topic", "Prior", "Current", "Direction", "Reading"],
          endHeading: "Sources",
          rows: read.items.map((item) => ({
            label: item.topic,
            cells: [item.prior || null, item.current || null, item.direction, item.text],
            end: <Trace href={href(item.line)} name={item.topic} />,
          })),
        }}
        figure={
          <ul className="flex flex-col divide-y divide-border-hairline">
            {read.items.map((item) => (
              <li
                key={item.line}
                className="flex min-w-0 items-start justify-between gap-3 py-3 first:pt-0 last:pb-0"
              >
                <div className="grid min-w-0 flex-1 gap-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <p className="text-small font-medium text-text-primary">{item.topic}</p>
                    <p className="text-small text-text-secondary tabular-nums">
                      {item.prior} <span aria-hidden="true">{"→"}</span>
                      <span className="sr-only"> to </span> {item.current}
                      {item.direction && (
                        <span className="ml-2 text-caption text-text-primary">
                          {item.direction}
                        </span>
                      )}
                    </p>
                  </div>
                  {item.text && <p className="text-small text-text-secondary">{item.text}</p>}
                </div>
                <Trace href={href(item.line)} name={item.topic} />
              </li>
            ))}
          </ul>
        }
      />
    ),
  };
}

/** The materiality word's mark: the table's own word, matched without regard to case, never recomputed. */
const MATERIALITY_TEXT: Readonly<Record<string, string>> = {
  high: "text-warning-text",
};

/** One screen: its topics as a list (topic, finding, then the module's own materiality, evidence and next step) over the table of the same cells. */
function ScreenTile({
  props,
  screen,
}: {
  props: LeadProps;
  screen: Extract<Screen, { state: "ready" }>;
}) {
  const href = leadHref(props);
  return (
    <CardFigureTile
      props={props}
      span={12}
      label={screen.title}
      kicker=""
      title={screen.title}
      line={screen.line}
      source={`the ${screen.title.toLowerCase()}`}
      table={{
        caption: screen.title,
        headers: screen.headers,
        rows: screen.rows,
        rowSources: screen.rows.map(([topic = ""], at) => (
          <Trace key={screen.lines[at]} href={href(screen.lines[at])} name={topic} />
        )),
      }}
    >
      <ul className="flex flex-col divide-y divide-border-hairline">
        {screen.rows.map((cells, at) => {
          const [topic = "", finding = "", materiality = "", evidence = "", next = ""] = cells;
          return (
            <li
              key={`${topic}-${String(screen.lines[at])}`}
              className="flex min-w-0 flex-col gap-1 py-3 first:pt-0 last:pb-0"
            >
              <div className="flex min-w-0 items-start justify-between gap-3">
                <p className="min-w-0 text-small text-text-primary">{finding}</p>
                <Trace href={href(screen.lines[at])} name={topic} />
              </div>
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <p className="text-caption text-text-tertiary">{topic}</p>{" "}
                {(materiality || evidence) && (
                  <p className="text-caption text-text-secondary">
                    {materiality && (
                      <>
                        <span className="text-text-tertiary">Materiality</span>{" "}
                        <span
                          className={cx(
                            "font-medium",
                            Object.hasOwn(MATERIALITY_TEXT, materiality.trim().toLowerCase())
                              ? MATERIALITY_TEXT[materiality.trim().toLowerCase()]
                              : undefined,
                          )}
                        >
                          {materiality}
                        </span>
                      </>
                    )}
                    {materiality && evidence && " \u00b7 "}
                    {evidence}{" "}
                  </p>
                )}
              </div>
              <p className="text-small text-text-secondary">
                <span className="text-text-tertiary">Next step</span>{" "}
                <span className="whitespace-pre-wrap text-text-secondary">{next}</span>
              </p>
            </li>
          );
        })}
      </ul>
    </CardFigureTile>
  );
}

/** CP-L10 in a credit screening run: the five screens, each a tile or, where it cannot be read, the gap tile. */
function Screens({ props }: { props: LeadProps }) {
  return (
    <>
      {readScreens(props.entry, props.run.pathway).map((screen) =>
        screen.state === "gap" ? (
          <CardGapTile key={screen.title} span={12} label={screen.title} kicker={screen.title}>
            {screen.reason}
          </CardGapTile>
        ) : (
          <ScreenTile key={screen.title} props={props} screen={screen} />
        ),
      )}
    </>
  );
}

/** CP-L10 in Credit Screening retains the legacy five-screen lead. */
export const CreditScreeningLead: Lead = (props) => (
  <LeadFrame props={props}>
    <Screens props={props} />
  </LeadFrame>
);
CreditScreeningLead.draws = [];

const SLOTS: readonly ModuleSlot[] = [
  {
    id: "key-figures",
    size: "table",
    title: "Key figures",
    label: "Key figures",
    read: keyFiguresSlot,
  },
  {
    id: "change-screen",
    size: "table",
    title: "Change screen",
    label: "Change screen",
    read: changeScreenSlot,
  },
];

/** The ordinary CP-L10 module is rendered by the shared fixed-slot frame. */
export const ShortSnapshotLead: Lead = () => null;
ShortSnapshotLead.draws = [];
ShortSnapshotLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
