import { displayNumber } from "@/utils/displayNumber";
import { PublishedSource } from "../PublishedTrace";
import { financialTable, slotSections } from "./foundation/financialSlots";
import { tableUnder } from "./kit/tables";
import { CardFigureTile, CardGapTile } from "./parts";
import { LeadFrame } from "./kit/LeadFrame";
import {
  BAR,
  GapSlot,
  Measured,
  SIZE,
  fittingTicks,
  gapSlotHeight,
  niceAxis,
  textWidth,
  type LegendEntry,
  type NiceAxis,
} from "./kit/marks";
import { UnreadFigures } from "./kit/UnreadFigures";
import { evidencePath, unitLabel } from "../../publishedReport";
import { safeText } from "./kit/reader";
import {
  bandGapText,
  end,
  chartTitleOf,
  readPeerBenchmark,
  shown,
  withUnit,
  type PeerGroup,
  type PeerRow,
  type PeerTable,
} from "./peerBenchmarkData";
import type { Lead, LeadProps, ModuleSlot } from "./types";

/*
 * CP-1C peer benchmark lead. Synthetic contract: built from the launcher's two range tables
 * (src/deploy_workflow/owners/cpos_launch_tables.py `_peer_range`); no retained real handoff exists
 * (CP-1C is blocked at the peer-data gate in every retained run), so this lead is unproven on a real run.
 */

const LANE = 16;
const PAD = 8;

type Label = { text: string; x: number; anchor: "start" | "middle" | "end"; kind: string };

/** Where a label of `width` px starts when it hangs from `x`, kept inside a figure `total` px wide. */
function startOf(x: number, anchor: Label["anchor"], width: number, total: number) {
  const from = anchor === "end" ? x - width : anchor === "middle" ? x - width / 2 : x;
  return Math.min(Math.max(from, 0), Math.max(total - width, 0));
}

/** Greedy lanes: a label drops to the next line when it would overlap one already placed on this line. */
function lanes(labels: Label[], total: number) {
  const placed: { from: number; to: number; lane: number }[] = [];
  return [...labels]
    .sort((a, b) => a.x - b.x)
    .map((label) => {
      const width = textWidth(label.text, SIZE.label);
      const from = startOf(label.x, label.anchor, width, total);
      let lane = 0;
      while (placed.some((p) => p.lane === lane && from < p.to + 6 && from + width > p.from - 6))
        lane += 1;
      placed.push({ from, to: from + width, lane });
      return { ...label, from, lane };
    });
}

function peersText(row: PeerRow) {
  if (row.drawing.kind === "pair") return "n = 1 · directional only (no cohort range)";
  if (row.count.kind === "gap") return "Peer count not supplied";
  return `${String(row.count.value)} ${row.count.value === 1 ? "peer" : "peers"}`;
}

function reading(row: PeerRow) {
  const unit = row.unit;
  const { drawing } = row;
  const count = peersText(row);
  if (drawing.kind === "conflict")
    return `${end(`${row.metric}: ${drawing.message}, so no range is drawn`)} ${end(count)}`;
  if (drawing.kind === "pair") {
    const peerDisplay = withUnit(drawing.peerWritten ?? drawing.peerText, unit);
    const issuerDisplay = withUnit(shown(row.issuer), unit);
    return `${end(`${row.metric}: ${drawing.peerName} ${peerDisplay}, issuer ${issuerDisplay}`)} ${end(count)}`;
  }
  const stated = (label: string, value: PeerRow["low"]) =>
    `${label} ${value.kind === "number" ? withUnit(shown(value), unit) : shown(value)}`;
  const parts = [
    stated("peer low", row.low),
    stated("median", row.median),
    stated("peer high", row.high),
    stated("issuer", row.issuer),
  ];
  return `${end(`${row.metric}: ${parts.join(", ")}`)} ${end(count)}`;
}

/** The gap keeps the handoff reason and the lead figure's source registration. */
function Slot({ x, y, width, text }: { x: number; y: number; width: number; text: string }) {
  return (
    <g className="[&_[data-gap]>rect]:fill-surface-subtle [&_[data-gap]>rect]:stroke-border-hairline [&_[data-gap]>rect]:[stroke-dasharray:none]">
      <GapSlot x={x} y={y} width={width} height={20} reason={text} text={text} />
    </g>
  );
}

/** The words a not-numeric issuer is drawn with: the module's own, never a page statement. */
const issuerWords = (row: PeerRow) =>
  row.issuer.kind === "gap" ? `issuer: ${row.issuer.reason}` : `issuer ${shown(row.issuer)}`;

function Strip({ row, axis, width }: { row: PeerRow; axis: NiceAxis; width: number }) {
  const { drawing, unit } = row;
  if (drawing.kind === "pair") {
    const x = (value: number) => axis.place(value, PAD, width - PAD);
    const issuerX = x(drawing.issuer);
    const peerX = x(drawing.peer);
    const peerText = `${drawing.peerName} ${withUnit(drawing.peerWritten ?? drawing.peerText, unit)}`;
    const issuerText = `issuer ${withUnit(shown(row.issuer), unit)}`;
    const labels: Label[] = [
      {
        text: peerText,
        x: peerX,
        anchor: drawing.peer <= drawing.issuer ? "end" : "start",
        kind: "peer",
      },
      {
        text: issuerText,
        x: issuerX,
        anchor: drawing.issuer < drawing.peer ? "end" : "start",
        kind: "issuer",
      },
    ];
    const placed = lanes(labels, width);
    const laneCount = Math.max(...placed.map((label) => label.lane)) + 1;
    const centre = laneCount * LANE + 16;
    const height = centre + 16;
    const kept = fittingTicks(axis, PAD, width - PAD, (text) => textWidth(text, SIZE.tick));
    return (
      <svg
        viewBox={`0 0 ${String(width)} ${String(height)}`}
        width="100%"
        role="img"
        aria-label={reading(row)}
        data-row={row.metric}
        className="block"
      >
        {kept.map((tick) => (
          <line
            key={tick.label}
            x1={x(tick.value)}
            x2={x(tick.value)}
            y1="2"
            y2={height - 2}
            className="stroke-border-hairline"
          />
        ))}
        <line
          x1={Math.min(peerX, issuerX)}
          x2={Math.max(peerX, issuerX)}
          y1={centre}
          y2={centre}
          strokeWidth="2"
          className="stroke-border-container"
        />
        <circle
          data-peer={drawing.peerText}
          cx={peerX}
          cy={centre}
          r={Math.abs(peerX - issuerX) < 2 ? "9" : "6"}
          strokeWidth="2"
          className="fill-surface-card stroke-chart-2"
        />
        <circle
          data-issuer={row.issuer.kind === "number" ? row.issuer.text : ""}
          cx={issuerX}
          cy={centre}
          r="7"
          strokeWidth="2"
          className="fill-chart-1 stroke-surface-card"
        />
        {placed.map((label) => (
          <text
            key={label.kind}
            data-label={label.kind}
            x={label.from}
            y={(label.lane + 1) * LANE}
            fontSize={SIZE.label}
            className={
              label.kind === "issuer"
                ? "fill-text-primary font-mono"
                : "fill-text-secondary font-mono"
            }
          >
            {label.text}
          </text>
        ))}
      </svg>
    );
  }
  if (drawing.kind !== "strip") {
    const text = drawing.kind === "conflict" ? drawing.message : bandGapText(row);
    const room = width - 2 * PAD;
    return (
      <svg
        viewBox={`0 0 ${String(width)} ${String(gapSlotHeight(room, 20, text) + 8)}`}
        width="100%"
        role="img"
        aria-label={reading(row)}
        data-row={row.metric}
        className="block"
      >
        <Slot x={PAD} y={4} width={room} text={text} />
      </svg>
    );
  }
  const x = (value: number) => axis.place(value, PAD, width - PAD);
  const top: Label[] = [
    {
      text: `low ${withUnit(shown(row.low), unit)}`,
      x: x(drawing.low),
      anchor: "end",
      kind: "low",
    },
    {
      text: `high ${withUnit(shown(row.high), unit)}`,
      x: x(drawing.high),
      anchor: "start",
      kind: "high",
    },
    ...(drawing.median === null
      ? []
      : [
          {
            text: `median ${withUnit(shown(row.median), unit)}`,
            x: x(drawing.median),
            anchor: "middle" as const,
            kind: "median",
          },
        ]),
  ];
  const placed = lanes(top, width);
  const laneCount = Math.max(...placed.map((label) => label.lane)) + 1;
  const bandY = laneCount * LANE + 8;
  const centre = bandY + 8;
  const issuerSlot = issuerWords(row);
  const slotWidth = Math.min(
    width - 2 * PAD,
    Math.max(150, textWidth(issuerSlot, SIZE.label) + 24),
  );
  const height =
    bandY +
    BAR +
    (drawing.issuer === null ? 12 + gapSlotHeight(slotWidth, 20, issuerSlot) + 6 : 34);
  const bandFrom = x(drawing.low);
  const bandTo = x(drawing.high);
  const issuerX = drawing.issuer === null ? null : x(drawing.issuer);
  const issuerText = `issuer ${withUnit(shown(row.issuer), unit)}`;
  const kept = fittingTicks(axis, PAD, width - PAD, (text) => textWidth(text, SIZE.tick));
  return (
    <svg
      viewBox={`0 0 ${String(width)} ${String(height)}`}
      width="100%"
      role="img"
      aria-label={reading(row)}
      data-row={row.metric}
      className="block"
    >
      {kept.map((tick) => (
        <line
          key={tick.label}
          x1={x(tick.value)}
          x2={x(tick.value)}
          y1="2"
          y2={height - 2}
          className="stroke-border-hairline"
        />
      ))}
      <rect
        data-band
        data-low={row.low.kind === "number" ? row.low.text : ""}
        data-high={row.high.kind === "number" ? row.high.text : ""}
        x={bandFrom}
        y={bandY}
        width={Math.max(3, bandTo - bandFrom)}
        height={BAR}
        rx="3"
        className="fill-chart-3"
      />
      {drawing.median !== null && (
        <line
          data-median={row.median.kind === "number" ? row.median.text : ""}
          x1={x(drawing.median)}
          x2={x(drawing.median)}
          y1={bandY - 4}
          y2={bandY + 20}
          strokeWidth="2.5"
          className="stroke-text-tertiary"
        />
      )}
      {placed.map((label) => (
        <text
          key={label.kind}
          data-label={label.kind}
          x={label.from}
          y={(label.lane + 1) * LANE}
          fontSize={SIZE.label}
          className="fill-text-secondary font-mono"
        >
          {label.text}
        </text>
      ))}
      {issuerX !== null && (
        <>
          <circle
            data-issuer={row.issuer.kind === "number" ? row.issuer.text : ""}
            cx={issuerX}
            cy={centre}
            r="7"
            strokeWidth="2"
            className="fill-chart-1 stroke-surface-card"
          />
          <text
            x={startOf(issuerX, "middle", textWidth(issuerText, SIZE.label), width)}
            y={centre + 28}
            fontSize={SIZE.label}
            className="fill-text-primary font-mono"
          >
            {issuerText}
          </text>
        </>
      )}
      {issuerX === null && <Slot x={PAD} y={centre + 12} width={slotWidth} text={issuerSlot} />}
    </svg>
  );
}

function Axis({ axis, width }: { axis: NiceAxis; width: number }) {
  const kept = fittingTicks(axis, PAD, width - PAD, (text) => textWidth(text, SIZE.tick));
  return (
    <svg
      viewBox={`0 0 ${String(width)} 22`}
      width="100%"
      aria-hidden="true"
      focusable="false"
      data-axis
      className="block"
    >
      {kept.map((tick, i) => (
        <text
          key={tick.label}
          x={axis.place(tick.value, PAD, width - PAD)}
          y="14"
          textAnchor={i === 0 ? "start" : i === kept.length - 1 ? "end" : "middle"}
          fontSize={SIZE.tick}
          className="fill-text-tertiary font-mono"
        >
          {tick.label}
        </text>
      ))}
    </svg>
  );
}

function Group({
  group,
  showUnit,
  showIssuerWithoutBand = false,
}: {
  group: PeerGroup;
  showUnit: boolean;
  showIssuerWithoutBand?: boolean;
}) {
  const values = group.rows.flatMap(({ drawing }) =>
    drawing.kind === "strip"
      ? [drawing.low, drawing.high, drawing.median, drawing.issuer]
      : drawing.kind === "pair"
        ? [drawing.issuer, drawing.peer]
        : [],
  );
  const suffix = /^[%x]$/i.test(group.unit) ? group.unit : "";
  const axis = niceAxis(
    values.filter((value) => value !== null),
    { zero: true, suffix },
  );
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {showUnit && group.unit && (
        <p className="text-caption text-text-tertiary">
          Reporting unit: {unitLabel(safeText(group.unit))}
        </p>
      )}
      <Measured fallback={640}>
        {(width) => (
          <>
            <ol className="flex min-w-0 flex-col gap-4">
              {group.rows.map((row) => (
                <li
                  key={`${row.metric}-${String(row.line)}`}
                  className="flex min-w-0 flex-col gap-1"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
                    <h4 className="text-small font-medium text-text-primary">{row.metric}</h4>
                    <span className="font-mono text-caption text-text-secondary">
                      {peersText(row)}
                    </span>
                  </div>
                  {showIssuerWithoutBand &&
                    row.drawing.kind !== "strip" &&
                    row.drawing.kind !== "pair" &&
                    row.issuer.kind === "number" && (
                      <p className="text-small text-text-secondary">
                        Issuer {displayNumber(row.issuer.text, row.unit)}
                      </p>
                    )}
                  {row.drawing.kind === "conflict" && (
                    <p className="text-caption text-gap-text">
                      The stated values conflict, so no range is drawn.
                    </p>
                  )}
                  <Strip row={row} axis={axis} width={width} />
                </li>
              ))}
            </ol>
            {group.rows.some(
              ({ drawing }) => drawing.kind === "strip" || drawing.kind === "pair",
            ) && <Axis axis={axis} width={width} />}
          </>
        )}
      </Measured>
    </div>
  );
}

const KIND_NAME = { percent: "percent metrics", multiples: "multiples" } as const;

/** A stated cell as the table shows it: a number as written, a gap, words or a count as written. */
const cellOf = (value: PeerRow["issuer"] | PeerRow["count"]) =>
  "written" in value && value.written ? value.written : safeText(value.text);

function PeerTile({
  props,
  table,
  span,
}: {
  props: LeadProps;
  table: PeerTable;
  span: 6 | 8 | 12;
}) {
  const basis = [...new Set(table.rows.flatMap(({ basis: note }) => (note ? [note] : [])))];
  const notes = [...new Set([...table.rows.flatMap((row) => row.notes), ...basis])];
  const name = `Peer range, ${KIND_NAME[table.kind]}`;
  const hasStrip = table.rows.some((row) => row.drawing.kind === "strip");
  const pairPeers = [
    ...new Set(
      table.rows.flatMap((row) => (row.drawing.kind === "pair" ? [row.drawing.peerName] : [])),
    ),
  ];
  const hasGapSwatch = table.rows.some(
    (row) =>
      row.drawing.kind === "gap" ||
      row.drawing.kind === "conflict" ||
      (row.drawing.kind === "strip" &&
        (row.issuer.kind !== "number" || row.median.kind !== "number")),
  );
  const legend: LegendEntry[] = [
    ...(hasStrip
      ? [{ kind: "bar" as const, tone: "prior" as const, text: "Peer low to peer high" }]
      : []),
    ...(pairPeers.length === 1
      ? [
          {
            kind: "ring" as const,
            tone: "secondary" as const,
            text: pairPeers[0] ?? "Peer (n = 1)",
          },
        ]
      : pairPeers.length > 1
        ? [{ kind: "ring" as const, tone: "secondary" as const, text: "Single peer (n = 1)" }]
        : []),
    { kind: "dot", text: "Issuer" },
    ...(hasGapSwatch ? [{ kind: "hatch" as const, text: "Not stated" }] : []),
  ];
  const tile = (
    <CardFigureTile
      props={props}
      span={span}
      label={name}
      kicker="One scale per unit"
      title={name}
      line={table.line}
      source={name.toLowerCase()}
      legend={legend}
      notes={notes}
      table={{
        caption: name,
        headers: ["Metric", "Issuer", "Peer low", "Peer median", "Peer high", "Peer count", "Unit"],
        rows: table.rows.map((row) => [
          row.metric,
          cellOf(row.issuer),
          cellOf(row.low),
          cellOf(row.median),
          cellOf(row.high),
          cellOf(row.count),
          unitLabel(safeText(row.unit)),
        ]),
      }}
    >
      <div className="flex min-w-0 flex-col gap-6">
        {table.groups.map((group) => (
          <Group
            key={group.unit || group.rows[0]?.metric}
            group={group}
            showUnit={table.groups.length > 1}
          />
        ))}
      </div>
    </CardFigureTile>
  );
  return (
    <div className="contents [&_[data-legend='hatch']_rect]:fill-surface-subtle [&_[data-legend='hatch']_rect]:stroke-border-hairline [&_[data-legend='hatch']_rect]:[stroke-dasharray:none]">
      {tile}
    </div>
  );
}

function Content(props: LeadProps) {
  const read = readPeerBenchmark(props.entry);
  const drawn = read.tables.flatMap((table) => chartTitleOf(table.heading) ?? []);
  if (!read.tables.length)
    return (
      <>
        <CardGapTile span={12} label="Peer range" kicker="Peer range">
          {read.gaps.join(" ")}
        </CardGapTile>
        <UnreadFigures lead={props} drawn={drawn} />
      </>
    );
  const both = read.tables.length > 1;
  const aside = (
    <div className="flex min-w-0 flex-col gap-4 lg:col-span-4">
      {read.gaps.map((gap) => (
        <CardGapTile key={gap} span={12} label="Peer range not drawn" kicker="Peer range">
          {gap}
        </CardGapTile>
      ))}
      {!read.outliers && (
        <CardGapTile
          span={12}
          label="Outliers and the peer table"
          kicker="Outliers and the peer table"
        >
          This page could not read the outliers or the peer table.
        </CardGapTile>
      )}
    </div>
  );
  return (
    <>
      {read.tables.map((table) => (
        <PeerTile key={table.kind} props={props} table={table} span={both ? 6 : 8} />
      ))}
      {/* One chart drawn: the tiles that say what is not drawn stand beside it, not under a half-empty row. */}
      {!both && (read.gaps.length > 0 || !read.outliers) && aside}
      {both && !read.outliers && (
        <CardGapTile
          span={12}
          label="Outliers and the peer table"
          kicker="Outliers and the peer table"
        >
          This page could not read the outliers or the peer table.
        </CardGapTile>
      )}
      <UnreadFigures lead={props} drawn={drawn} />
    </>
  );
}

/** CP-1C: a range strip per metric, the issuer marked; percent metrics and multiples on separate axes. */
export const PeerBenchmarkLead: Lead = function PeerBenchmarkLead(props) {
  return (
    <LeadFrame props={props}>
      <Content {...props} />
    </LeadFrame>
  );
};
// The peer range strips are the module's typed range figures, drawn by this lead.
PeerBenchmarkLead.draws = ["figures"];

function rangeSlot(lead: LeadProps) {
  const read = readPeerBenchmark(lead.entry);
  if (!read.tables.length) return null;
  return {
    sectionLines: slotSections(
      lead.entry,
      read.tables.map(({ line }) => line),
    ),
    content: (
      <div className="grid gap-6">
        {read.tables.map((table) => (
          <div data-trace-item key={table.line} className="grid min-w-0 gap-3">
            <div className="flex items-start justify-between gap-2">
              <h4 className="text-small font-medium text-text-primary">
                {table.kind === "percent" ? "Percent metrics" : "Multiples"}
              </h4>
              <PublishedSource
                href={evidencePath(lead.run.folder, lead.entry, table.line)}
                name={`Peer range, ${KIND_NAME[table.kind]}`}
                context={{
                  heading: `Peer range, ${KIND_NAME[table.kind]}`,
                  statement: "",
                  details: [],
                  notes: { limitations: [...new Set(table.rows.flatMap((row) => row.notes))] },
                }}
              >
                Source
              </PublishedSource>
            </div>
            {table.groups.map((group) => (
              <Group
                key={group.rows[0]?.line}
                group={group}
                showUnit={table.groups.length > 1}
                showIssuerWithoutBand
              />
            ))}
          </div>
        ))}
      </div>
    ),
  };
}

function peersSlot(lead: LeadProps) {
  const table = tableUnder(lead.entry, "T4.1 Peer universe register");
  if (!table) return null;
  const fields = ["Entity Name", "Peer Category Label", "Usable For"];
  const columns = fields.map((field) => table.headers.indexOf(field));
  if (columns.some((index) => index < 0)) return null;
  const category = table.headers.indexOf("Peer Category Label");
  return financialTable(
    lead,
    {
      ...table,
      headers: ["Peer", "Category", "Use"],
      rows: table.rows
        .filter(
          ({ cells }) =>
            !/^(?:borrower\/issuer|excluded\/not comparable)$/i.test(cells[category]?.trim() ?? ""),
        )
        .map(({ line, cells }) => ({ line, cells: columns.map((at) => cells[at] ?? "") })),
    },
    "Peers",
    new Set(),
  );
}

const peerSlots: readonly ModuleSlot[] = [
  { id: "peer-range", size: "table", title: "Peer range", label: "Peer range", read: rangeSlot },
  { id: "peers", size: "table", title: "Peers", label: "Peers", read: peersSlot },
];

PeerBenchmarkLead.slots = peerSlots;
