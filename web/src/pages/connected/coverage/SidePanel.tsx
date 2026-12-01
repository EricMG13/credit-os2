import { XClose } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { displayNumber } from "@/utils/displayNumber";
import {
  columnStats,
  F_COVER,
  LIQUIDITY,
  shownIn,
  F_NET,
  instrumentsOf,
  marketDrawn,
  marketPosition,
  peersOf,
  ratingOf,
  threeYear,
  type Column,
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

function Quartiles({ data, rows, row, column }: { data: Reply; rows: readonly Row[]; row: Row; column: Column }) {
  const shown = shownIn(data, row, column);
  const cell = { value: shown.value, unit: shown.unit ?? shown.cell?.unit ?? "" };
  const stats = columnStats(rows, column)?.stats ?? null;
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
          {cell.value === null ? "No figure in this period group." : "Fewer than three issuers have a figure; no quartiles."}
        </p>
      )}
    </li>
  );
}

export function SidePanel({ data, group, rows, row, onClose }: Props) {
  const { issuer } = row;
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
  const news = data.news && Object.hasOwn(data.news, issuer.key) ? data.news[issuer.key] : undefined;
  const held = threeYear(instrumentsOf(data.market, issuer.key));
  const all = rows.flatMap((item) => instrumentsOf(data.market, item.issuer.key));
  const place = held ? marketPosition(all, held, "dm") : null;
  const stories = news?.stories.slice(0, 3) ?? [];

  return (
    <aside className="cs-cov-card cs-cov-panel flex flex-col gap-5" aria-label={`${issuer.name} panel`}>
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-display text-h3 wrap-anywhere">
            {run ? (
              <a href={`/report/${encodeURIComponent(run.folder)}`} className="text-text-link hover:underline">
                {issuer.name}
              </a>
            ) : (
              issuer.name
            )}
          </h2>
          <p className="text-small text-text-secondary">
            {issuer.sector ?? "Sector not recorded"} · {group.label.split(" (")[0]}
            {rating && rating.composite !== "NR" ? ` · ${rating.composite} (composite, computed)` : ""}
            {rating?.reason ? ` · ${rating.reason}` : ""}
          </p>
        </div>
        <button type="button" className="cs-cov-open" aria-label="Close panel" onClick={onClose}>
          <XClose className="size-4" aria-hidden="true" />
        </button>
      </header>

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
        {peers && peers.peers.length > 0 ? (
          <ul className="flex flex-col gap-1.5">
            {peers.peers.map((peer) => (
              <li key={peer.issuer} className="flex items-baseline justify-between gap-2 text-small">
                <span className="min-w-0 wrap-anywhere">
                  {peer.name} <span className="text-text-secondary">{peer.named ? "named in the peer benchmark" : "computed"}</span>
                </span>
                <span className="tabular-nums">{peer.netLeverage === null ? "–" : displayNumber(peer.netLeverage, "x")}</span>
              </li>
            ))}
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
          <p className="text-small text-text-secondary">–</p>
        )}
        {news && news.channel && (
          <a href={news.channel} className="mt-1 inline-block text-small text-text-link hover:underline">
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
  );
}
