import { useEffect, useId, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { XClose } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { displayNumber } from "@/utils/displayNumber";
import { AgencyMark } from "./AgencyMark";
import {
  agenciesOf,
  columnStats,
  F_COVER,
  LIQUIDITY,
  shownIn,
  F_NET,
  instrumentsOf,
  marketDrawn,
  marketPosition,
  missingWhy,
  netLeverageUnit,
  peersOf,
  peerWhy,
  ratingOf,
  rowsOf,
  RUN_START,
  threeYear,
  type Column,
  type ColumnStats,
  type PeriodGroup,
  type Reply,
  type Row,
} from "./model";
import type { Stats } from "./coverageMath";

type Props = {
  data: Reply;
  group: PeriodGroup;
  /** The filtered rows of the group: the quartiles are over these. */
  rows: readonly Row[];
  row: Row;
  onClose: () => void;
};

const SW = 220;

/** Min to max, the box from first to third quartile, the median tick and the issuer's mark. */
function Strip({ stats, value }: { stats: Stats; value: string }) {
  const [lo, hi] = [Number(stats.min), Number(stats.max)];
  const at = (v: string) => 8 + ((Number(v) - lo) / (hi - lo || 1)) * (SW - 16);
  return (
    <svg viewBox={`0 0 ${String(SW)} 26`} className="w-full" aria-hidden="true">
      <line x1={at(stats.min)} x2={at(stats.max)} y1={13} y2={13} className="cs-cov-grid" />
      <rect x={at(stats.q1)} y={7} width={Math.max(at(stats.q3) - at(stats.q1), 1)} height={12} className="cs-cov-quartile" />
      <line x1={at(stats.median)} x2={at(stats.median)} y1={5} y2={21} className="cs-cov-median" />
      <circle cx={at(value)} cy={13} r={5} className="cs-cov-dot" />
    </svg>
  );
}

const NO_UNIT = "no unit stated";
const NO_FIGURE = "no figure in this period group";

/** A reason as a sentence of the panel (the grid draws the same words as a title). */
const sentence = (reason: string) => `${reason.charAt(0).toUpperCase()}${reason.slice(1).replace(/\.$/u, "")}.`;

/** Why a figure is not set against the group: its unit or heading is not the cohort's (R16-8). */
function notCompared(unit: string, heading: string, group: ColumnStats): string {
  if (unit !== group.unit) return `Not compared: ${unit || NO_UNIT} against the group's ${group.unit || NO_UNIT}.`;
  if (heading !== group.heading) return `Not compared: ${heading} against the group's ${group.heading}.`;
  return "Not compared with the group.";
}

function Quartiles({ data, rows, row, column }: { data: Reply; rows: readonly Row[]; row: Row; column: Column }) {
  const shown = shownIn(data, row, column);
  const cell = { value: shown.value, unit: shown.unit ?? shown.cell?.unit ?? "" };
  const group = columnStats(rows, column);
  const member = group?.members.some((item) => item.issuer === row.issuer.key) ?? false;
  const stats = member ? (group?.stats ?? null) : null;
  const unit = cell.unit;
  return (
    <li className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-small text-text-secondary">{column.fieldLabel}</span>
        <span className="font-medium tabular-nums">
          {cell.value === null ? "–" : displayNumber(cell.value, unit, "inline")}
        </span>
      </div>
      {cell.value !== null && stats ? (
        <>
          <Strip stats={stats} value={cell.value} />
          <p className="text-caption text-text-secondary">
            Quartiles {displayNumber(stats.q1, unit)} · median {displayNumber(stats.median, unit)} ·{" "}
            {displayNumber(stats.q3, unit)}, {stats.count} issuers, computed
          </p>
        </>
      ) : (
        <p className="text-caption text-text-secondary">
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

/** Below 1440 the panel is a drawer over the grid (clean-sheet-coverage.css; R16-7). */
const DRAWER = "(max-width: 1439px)";
const hasMedia = () => typeof window.matchMedia === "function";
const isDrawer = () => hasMedia() && window.matchMedia(DRAWER).matches;
const watchDrawer = (notify: () => void) => {
  if (!hasMedia()) return () => undefined;
  const query = window.matchMedia(DRAWER);
  query.addEventListener("change", notify);
  return () => {
    query.removeEventListener("change", notify);
  };
};

/**
 * R16-14: as a drawer the panel is modal, so the rest of the page (the app's navigation, the
 * header, the rail and the grid) is inert while it is open: Tab and Shift+Tab stay inside it and
 * cannot land on a row the drawer covers. Every sibling of the panel and of its ancestors up to
 * the body is made inert, except the backdrop `keep`; the caller releases only those returned.
 * The app's command palette (a dialog in the shell) is outside the panel too, and stays inert
 * until the drawer has closed.
 */
function inertOutside(node: Element, keep: Element | null): Element[] {
  const made: Element[] = [];
  for (let at: Element | null = node; at && at !== document.body; at = at.parentElement) {
    for (const sibling of at.parentElement?.children ?? []) {
      if (sibling === at || sibling === keep || sibling.hasAttribute("inert")) continue;
      sibling.setAttribute("inert", "");
      made.push(sibling);
    }
  }
  return made;
}

/** The button that opens an issuer's panel, so closing the panel can hand focus back to its row. */
function openerOf(issuer: string): HTMLElement | undefined {
  return [...document.querySelectorAll<HTMLElement>("[data-open-panel]")].find(
    (node) => node.dataset.openPanel === issuer,
  );
}

export function SidePanel({ data, group, rows, row, onClose }: Props) {
  const { issuer } = row;
  const heading = useRef<HTMLHeadingElement>(null);
  const aside = useRef<HTMLElement>(null);
  const backdrop = useRef<HTMLDivElement>(null);
  const closing = useRef(false);
  const headingId = useId();
  const suffixId = useId();
  const drawer = useSyncExternalStore(watchDrawer, isDrawer);
  const close = () => {
    closing.current = true;
    onClose();
  };
  // R16-14: as a drawer the page outside is inert and focus is in the panel (on open, and when the
  // window narrows with the panel open). The cleanup runs when the panel unmounts or the drawer
  // widens: the page is released first and only then does a close hand focus back to the row's
  // button, because a browser does not focus a node inside an inert subtree.
  useLayoutEffect(() => {
    const node = aside.current;
    const made = drawer && node ? inertOutside(node, backdrop.current) : [];
    // R16-23: opening the panel moves focus to its heading, as a drawer or as the third column (no trap, no inert).
    if (node && !node.contains(document.activeElement)) heading.current?.focus();
    const exit = closing;
    return () => {
      for (const sibling of made) sibling.removeAttribute("inert");
      if (exit.current) openerOf(issuer.key)?.focus();
    };
  }, [drawer, issuer.key]);
  // Escape, and Cmd/Ctrl+K, close the drawer. Cmd/Ctrl+K is not stopped: it goes on to open the
  // app's command palette, which then returns to the row's button.
  useEffect(() => {
    if (!drawer) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const palette =
        event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && !event.repeat;
      if (event.key !== "Escape" && !palette) return;
      closing.current = true;
      onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [drawer, onClose]);
  const run = issuer.runs[0];
  const rating = ratingOf(data, issuer.key);
  const columns: Column[] = ([
    [F_NET, "net leverage"],
    [F_COVER, "interest cover"],
  ] as const).map(([field, label]) => ({
    id: `fact:${field}`,
    label,
    numeric: true,
    field,
    fieldLabel: label,
  }));
  columns.push({ id: LIQUIDITY, label: "Liquidity", numeric: true, fieldLabel: "liquidity (cash + undrawn, computed)" });
  const peers = peersOf(data.peers, group.id, issuer.key);
  const everyone = rowsOf(data, group);
  const unitOfPeer = (key: string) => netLeverageUnit(everyone, key);
  const held = threeYear(instrumentsOf(data.market, issuer.key));
  const news = data.news && Object.hasOwn(data.news, issuer.key) ? data.news[issuer.key] : undefined;
  const all = rows.flatMap((item) => instrumentsOf(data.market, item.issuer.key));
  const place = held ? marketPosition(all, held, "dm") : null;
  const stories = news?.stories.slice(0, 3) ?? [];

  return (
    <>
      {drawer && (
        <div
          ref={backdrop}
          className="cs-cov-backdrop"
          aria-hidden="true"
          onClick={close}
          onMouseDown={(event) => {
            event.preventDefault();
          }}
        />
      )}
    <aside
      ref={aside}
      className="cs-cov-card cs-cov-panel flex flex-col gap-5"
      aria-labelledby={`${headingId} ${suffixId}`}
      role={drawer ? "dialog" : undefined}
      aria-modal={drawer ? true : undefined}
    >
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id={headingId} ref={heading} tabIndex={-1} className="font-display text-h3 wrap-anywhere focus:outline-none">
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
          </h2>
          <p className="text-small text-text-secondary">
            {issuer.sector ?? "Sector not recorded"} · {group.label.split(" (")[0]}
          </p>
        </div>
        <button type="button" className="cs-cov-open" aria-label="Close panel" onClick={close}>
          <XClose className="size-4" aria-hidden="true" />
        </button>
        <span id={suffixId} hidden>
          panel
        </span>
      </header>

      <section aria-label="Ratings">
        <h3 className="mb-2 text-small font-semibold">Ratings</h3>
        {rating && rating.composite !== "NR" && (
          <p className="text-small">
            <span className="font-medium">{rating.composite}</span>{" "}
            <span className="cs-cov-computed">computed composite</span>
            {rating.source === RUN_START && <span className="text-text-secondary"> · {RUN_START}</span>}
          </p>
        )}
        {agenciesOf(rating).length > 0 ? (
          <ul className="mt-1 flex flex-col gap-1">
            {agenciesOf(rating).map((item) => (
              <li key={item.agency} className="flex items-baseline justify-between gap-2 text-small">
                <span className="text-text-secondary">{item.agency}</span>
                <AgencyMark item={item} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-small text-text-secondary">
            No agency rating{rating?.reason ? `: ${rating.reason}` : ""}.
          </p>
        )}
      </section>

      <section aria-label="Figures against the group">
        <h3 className="mb-2 text-small font-semibold">Against the group</h3>
        <ul className="flex flex-col gap-4">
          {columns.map((column) => (
            <Quartiles key={column.id} data={data} rows={rows} row={row} column={column} />
          ))}
          <li className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-small text-text-secondary">3Y DM</span>
              <span className="font-medium tabular-nums">{held ? marketDrawn(held.dm) : "–"}</span>
            </div>
            <p className="text-caption text-text-secondary">{place ? place.text : "No market group of three to compare with."}</p>
          </li>
        </ul>
      </section>

      <section aria-label="Nearest peers">
        <h3 className="mb-2 text-small font-semibold">Nearest peers</h3>
        <p className="mb-1 text-caption text-text-secondary">
          by named peers, then sector, rating bucket and net leverage, computed
        </p>
        {peers && (
          <p className="mb-1.5 text-small">
            {peers.netLeverage === null
              ? "No net leverage for this issuer"
              : `This issuer: net leverage ${displayNumber(peers.netLeverage, unitOfPeer(issuer.key))}`}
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
                <li key={peer.issuer} className="flex items-baseline justify-between gap-2 text-small">
                  <span className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                    <span className="min-w-0 wrap-anywhere">{peer.name}</span>
                    <span className="rounded-ds-sm bg-surface-subtle px-1.5 py-0.5 text-caption text-text-secondary">
                      {why}
                    </span>
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-right tabular-nums text-text-secondary">
                    {peer.netLeverage === null ? (
                      "no net leverage"
                    ) : (
                      <>
                        <span className={words}>net leverage </span>
                        {displayNumber(peer.netLeverage, unitOfPeer(peer.issuer))}
                      </>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-small text-text-secondary">No peers to name.</p>
        )}
        {peers?.fewer && <p className="mt-1 text-caption text-text-secondary">Fewer than three comparable issuers.</p>}
      </section>

      <section aria-label="Latest stories">
        <h3 className="mb-2 text-small font-semibold">Latest stories</h3>
        {stories.length > 0 ? (
          <ul className="flex flex-col gap-1.5">
            {stories.map((story) => (
              <li key={story.id} className="text-small">
                <span className="text-text-secondary">{story.date} · </span>
                {story.headline}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-small text-text-secondary">{data.newsError ?? "–"}</p>
        )}
        {news && news.channel && (
          // The channel is a hash path inside Signal (R17); Signal is its own page, so it leaves Coverage (R16-26).
          <a href={`/signal${news.channel}`} className="mt-1 inline-block text-small text-text-link hover:underline">
            Open the Signal channel
          </a>
        )}
      </section>

      {run && (
        <Button href={`/report/${encodeURIComponent(run.folder)}`} color="primary" size="sm">
          Open report
        </Button>
      )}
    </aside>
    </>
  );
}
