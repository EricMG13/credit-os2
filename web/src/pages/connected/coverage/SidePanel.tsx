import { useLayoutEffect, useRef } from "react";
import { XClose } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { StaleMark } from "@/components/gap/StaleMark";
import { displayNumber } from "@/utils/displayNumber";
import { AgencyMark } from "./AgencyMark";
import {
  agenciesOf,
  columnStats,
  dmMark,
  F_COVER,
  LIQUIDITY,
  shownIn,
  F_NET,
  marketText,
  missingWhy,
  netLeverageUnit,
  peersOf,
  peerWhy,
  ratingOf,
  rowsOf,
  RUN_START,
  type Column,
  type ColumnStats,
  type PeriodGroup,
  type Reply,
  type Row,
} from "./model";
import type { Stats } from "./coverageMath";
import { instrumentStale, sectorOf, type SectorView } from "./rvReply";
import type { PanelDepth } from "../coverageBento/layoutModel";

type Props = {
  data: Reply;
  group: PeriodGroup;
  /** The filtered rows of the group: the quartiles are over these. */
  rows: readonly Row[];
  row: Row;
  onClose: () => void;
  /** Compact (default): the figures and the peers. Detailed adds Ratings and Latest stories (S6-Q15). */
  depth?: PanelDepth;
};

const SW = 220;

/** Min to max, the box from first to third quartile, the median tick and the issuer's mark. */
function Strip({ stats, value }: { stats: Stats; value: string }) {
  const [lo, hi] = [Number(stats.min), Number(stats.max)];
  const at = (v: string) => 8 + ((Number(v) - lo) / (hi - lo || 1)) * (SW - 16);
  return (
    <svg viewBox={`0 0 ${String(SW)} 26`} className="w-full" aria-hidden="true">
      <line x1={at(stats.min)} x2={at(stats.max)} y1={13} y2={13} className="cs-cov-grid" />
      <rect
        x={at(stats.q1)}
        y={7}
        width={Math.max(at(stats.q3) - at(stats.q1), 1)}
        height={12}
        className="cs-cov-quartile"
      />
      <line x1={at(stats.median)} x2={at(stats.median)} y1={5} y2={21} className="cs-cov-median" />
      <circle cx={at(value)} cy={13} r={5} className="cs-cov-dot" />
    </svg>
  );
}

/** The sector words of the panel's heading: the line and the optional L3 line (phase-c-plan.md 3.7). */
function sectorLines(view: SectorView, group: string): { line: string; l3: string | null } {
  if (view.kind === "not known") return { line: `Sector not known · ${group}`, l3: null };
  if (view.kind === "unclassified") {
    const l3 =
      view.l3 === null ? null : `${view.l3From === "run" ? "Run sector: " : "L3: "}${view.l3}`;
    return { line: `Unclassified · ${group}`, l3 };
  }
  const level = view.l2 === null ? view.l1 : `${view.l1} · ${view.l2}`;
  return { line: `${level} · ${group}`, l3: view.l3 === null ? null : `L3: ${view.l3}` };
}

const NO_UNIT = "no unit stated";
const NO_FIGURE = "no figure in this period group";

/** A reason as a sentence of the panel (the grid draws the same words as a title). */
const sentence = (reason: string) =>
  `${reason.charAt(0).toUpperCase()}${reason.slice(1).replace(/\.$/u, "")}.`;

/** Why a figure is not set against the group: its unit or heading is not the cohort's (R16-8). */
function notCompared(unit: string, heading: string, group: ColumnStats): string {
  if (unit !== group.unit)
    return `Not compared: ${unit || NO_UNIT} against the group's ${group.unit || NO_UNIT}.`;
  if (heading !== group.heading)
    return `Not compared: ${heading} against the group's ${group.heading}.`;
  return "Not compared with the group.";
}

function Quartiles({
  data,
  rows,
  row,
  column,
}: {
  data: Reply;
  rows: readonly Row[];
  row: Row;
  column: Column;
}) {
  const shown = shownIn(data, row, column);
  const cell = { value: shown.value, unit: shown.unit ?? shown.cell?.unit ?? "" };
  const group = columnStats(rows, column);
  const member = group?.members.some((item) => item.issuer === row.issuer.key) ?? false;
  const stats = member ? (group?.stats ?? null) : null;
  const unit = cell.unit;
  return (
    <li className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-small text-text-small-strong">{column.fieldLabel}</span>
        <span className="font-medium tabular-nums">
          {cell.value === null ? "–" : displayNumber(cell.value, unit, "inline")}
        </span>
      </div>
      {cell.value !== null && stats ? (
        <>
          <Strip stats={stats} value={cell.value} />
          <p className="text-caption text-text-small-strong">
            Quartiles {displayNumber(stats.q1, unit)} · median {displayNumber(stats.median, unit)} ·{" "}
            {displayNumber(stats.q3, unit)}, {stats.count} issuers, computed
          </p>
        </>
      ) : (
        <p className="text-caption text-text-small-strong">
          {cell.value === null
            ? sentence(column.field ? missingWhy(data, row, column.field) : NO_FIGURE)
            : group && !member
              ? notCompared(unit, shown.cell?.heading ?? "liquidity", group)
              : "Fewer than three issuers have a figure; no quartiles."}
        </p>
      )}
    </li>
  );
}

/** The button that opens an issuer's panel, so closing the panel can hand focus back to its row. */
function openerOf(issuer: string): HTMLElement | undefined {
  return [...document.querySelectorAll<HTMLElement>("[data-open-panel]")].find(
    (node) => node.dataset.openPanel === issuer,
  );
}

export function SidePanel({ data, group, rows, row, onClose, depth = "compact" }: Props) {
  const { issuer } = row;
  const heading = useRef<HTMLHeadingElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const closing = useRef(false);
  const close = () => {
    closing.current = true;
    onClose();
  };
  // R16-23: opening the panel moves focus to its heading. It is a card of the side stack, never a
  // drawer (G-24): no dialog, no backdrop, nothing inert, no Escape handler. Close hands focus back
  // to the row's button once the body has unmounted.
  useLayoutEffect(() => {
    const node = body.current;
    if (node && !node.contains(document.activeElement)) {
      // Focus without the browser's own scroll: the card sits at the foot of the side stack, so bring
      // its heading to the top when it, or the panel heading under it, is off screen (E-CV-13).
      heading.current?.focus({ preventScroll: true });
      const title = node.closest("section")?.querySelector("h2");
      const off = (el: Element | null | undefined) => {
        const box = el?.getBoundingClientRect();
        return box !== undefined && (box.top < 0 || box.bottom > window.innerHeight);
      };
      if (off(title) || off(heading.current)) title?.scrollIntoView({ block: "start" });
    }
    const exit = closing;
    return () => {
      if (exit.current) openerOf(issuer.key)?.focus();
    };
  }, [issuer.key]);
  const run = issuer.runs[0];
  const rating = ratingOf(data, issuer.key);
  const columns: Column[] = (
    [
      [F_NET, "net leverage"],
      [F_COVER, "interest cover"],
    ] as const
  ).map(([field, label]) => ({
    id: `fact:${field}`,
    label,
    numeric: true,
    field,
    fieldLabel: label,
  }));
  columns.push({
    id: LIQUIDITY,
    label: "Liquidity",
    numeric: true,
    fieldLabel: "liquidity (cash + undrawn, computed)",
  });
  const peers = peersOf(data.peers, group.id, issuer.key);
  const everyone = rowsOf(data, group);
  const unitOfPeer = (key: string) => netLeverageUnit(everyone, key);
  const { held, place, why } = dmMark(data, issuer.key);
  const dmValue = held ? marketText(held.dm, "dm") : null;
  // S6-Q28: the panel draws a negative with the inline dash, the grid with brackets.
  const dmText =
    held && dmValue !== null ? displayNumber(dmValue, held.dm.unit ?? "", "inline") : "–";
  const sector = sectorOf(data, issuer);
  const sectorWords = sectorLines(sector, group.label.split(" (")[0] ?? group.label);
  // C3-Q6: one stale mark for the card, on the sector line, when the 3Y instrument or the sector is a kept
  // read; never beside a value.
  const dmStale = held !== null && instrumentStale(data, held);
  const sectorStale = sector.kind !== "not known" && sector.stale;
  const news =
    data.news && Object.hasOwn(data.news, issuer.key) ? data.news[issuer.key] : undefined;
  const stories = news?.stories.slice(0, 3) ?? [];

  return (
    <div ref={body} className="flex flex-col gap-5">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3
            ref={heading}
            tabIndex={-1}
            className="font-display text-h3 wrap-anywhere focus:outline-none"
          >
            {run ? (
              <a
                href={`/report/${encodeURIComponent(run.folder)}`}
                className="inline-flex min-h-8 items-center text-text-link hover:underline"
              >
                {issuer.name}
              </a>
            ) : (
              issuer.name
            )}
          </h3>
          <p className="text-small text-text-small-strong">
            {sectorWords.line}
            {(sectorStale || dmStale) && (
              <>
                {" "}
                <StaleMark />
              </>
            )}
          </p>
          {sectorWords.l3 !== null && (
            <p className="text-small text-text-small-strong">{sectorWords.l3}</p>
          )}
        </div>
        <button type="button" className="cs-cov-open" aria-label="Close panel" onClick={close}>
          <XClose className="size-4" aria-hidden="true" />
        </button>
      </header>

      <section aria-label="Figures against the group">
        <h4 className="mb-2 text-small font-semibold">Against the group</h4>
        <ul className="flex flex-col gap-4">
          {columns.map((column) => (
            <Quartiles key={column.id} data={data} rows={rows} row={row} column={column} />
          ))}
          <li className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-small text-text-small-strong">3Y DM</span>
              <span className="font-medium tabular-nums">{dmText}</span>
            </div>
            <p className="text-caption text-text-small-strong">{place ? place.text : why}</p>
          </li>
        </ul>
      </section>

      <section aria-label="Nearest peers">
        <h4 className="mb-2 text-small font-semibold">Nearest peers</h4>
        <p className="mb-1 text-caption text-text-small-strong">
          by named peers, then sector, rating bucket and net leverage, computed
        </p>
        {peers && (
          <p className="mb-1.5 text-small">
            {peers.netLeverage === null
              ? "This issuer: net leverage not written"
              : `This issuer: net leverage ${displayNumber(peers.netLeverage, unitOfPeer(issuer.key), "inline")}`}
          </p>
        )}
        {peers && peers.peers.length > 0 ? (
          <ul className="flex flex-col gap-1.5">
            {peers.peers.map((peer) => {
              const why = peerWhy(data, issuer, peer, peers.netLeverage !== null);
              // R16-12: the basis is a small tag beside the name and the figure sits on the right; where the
              // tag already says "net leverage" the figure's words are kept for readers of the page only.
              const words = why === "closest net leverage" ? "sr-only" : "";
              return (
                <li
                  key={peer.issuer}
                  className="flex items-baseline justify-between gap-2 text-small"
                >
                  <span className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                    <span className="min-w-0 wrap-anywhere">{peer.name}</span>
                    <span className="rounded-ds-sm bg-surface-subtle px-1.5 py-0.5 text-caption text-text-small-strong">
                      {why}
                    </span>
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-right tabular-nums text-text-small-strong">
                    {peer.netLeverage === null ? (
                      "net leverage not written"
                    ) : (
                      <>
                        <span className={words}>net leverage </span>
                        {displayNumber(peer.netLeverage, unitOfPeer(peer.issuer), "inline")}
                      </>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-small text-text-small-strong">No peers to name.</p>
        )}
        {peers?.fewer && (
          <p className="mt-1 text-caption text-text-small-strong">
            Fewer than three comparable issuers.
          </p>
        )}
      </section>

      {depth === "detailed" && (
        <>
          <section aria-label="Ratings">
            <h4 className="mb-2 text-small font-semibold">Ratings</h4>
            {rating && rating.composite !== "NR" && (
              <p className="text-small">
                <span className="font-medium">{rating.composite}</span>{" "}
                <span className="cs-cov-computed">computed composite</span>
                {rating.source === RUN_START && (
                  <span className="text-text-small-strong"> · {RUN_START}</span>
                )}
              </p>
            )}
            {agenciesOf(rating).length > 0 ? (
              <ul className="mt-1 flex flex-col gap-1">
                {agenciesOf(rating).map((item) => (
                  <li
                    key={item.agency}
                    className="flex items-baseline justify-between gap-2 text-small"
                  >
                    <span className="text-text-small-strong">{item.agency}</span>
                    <AgencyMark item={item} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-small text-text-small-strong">
                No agency rating{rating?.reason ? `: ${rating.reason}` : ""}.
              </p>
            )}
          </section>

          <section aria-label="Latest stories">
            <h4 className="mb-2 text-small font-semibold">Latest stories</h4>
            {stories.length > 0 ? (
              <ul className="flex flex-col gap-1.5">
                {stories.map((story) => (
                  <li key={story.id} className="text-small">
                    <span className="text-text-small-strong">{story.date} · </span>
                    {story.headline}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-small text-text-small-strong">{data.newsError ?? "–"}</p>
            )}
            {news && news.channel && (
              // The channel is a hash path inside Signal (R17); Signal is its own page, so it leaves Coverage (R16-26).
              <a
                href={`/signal${news.channel}`}
                className="mt-1 inline-block text-small text-text-link hover:underline"
              >
                Open the Signal channel
              </a>
            )}
          </section>
        </>
      )}

      {run && (
        <Button href={`/report/${encodeURIComponent(run.folder)}`} color="primary" size="sm">
          Open report
        </Button>
      )}
    </div>
  );
}
