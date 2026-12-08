import { useId } from "react";
import { Measured, wrap } from "../report/leads/kit/marks";
import { STATED_GAP_EXACT } from "../statedGap";
import type { Refuse, SourceTable } from "./visualData";

const MAP = ["From", "Relationship", "Edge type", "To", "Evidence"];
const STANDARD = { width: 176, height: 68, column: 332, row: 118, pad: 20 };
const COMPACT = { width: 132, height: 64, column: 186, row: 88, pad: 12 };
const DASHES = [undefined, "7 4", "3 4", "10 4 2 4"];
const STRESS_TYPES = new Map<string, number>([
  ["explanation", 0],
  ["assumption", 1],
  ["test outcome", 2],
]);
type Edge = { from: string; to: string; type: string; relationship: string; evidence: string };
type Point = { x: number; y: number };

type Box = typeof STANDARD;

// A node is as wide as it can be down to this, with at least MIN_GAP of arrow and number between
// columns; a map that does not fit at those is listed instead of drawn (the connection key), unless
// `scrollWhenWide` opts into a scrollable full-spacing diagram.
const MIN_NODE = 112;
const MIN_GAP = 40;
const SCROLL_MIN_NODE = 152;
const SCROLL_MIN_GAP = 72;
const NODE_TEXT = 14;
const NODE_LINE = 22;
const NODE_PAD = 20;
const BADGE_RADIUS = 9;
const BADGE_CLEARANCE = 22;
const BADGE_T_STEPS = [0.5, 0.36, 0.64, 0.24, 0.76, 0.16, 0.84, 0.43, 0.57] as const;

/** The box with its height grown for the longest name, so no name is clamped. */
function sized(edges: Edge[], box: Box): Box {
  const lines = Math.max(
    1,
    ...edges.flatMap(({ from, to }) =>
      [from, to].map((name) =>
        wrap(name, box.width - NODE_PAD, NODE_TEXT).reduce(
          (sum, line) =>
            sum + Math.ceil((line.length * NODE_TEXT * 0.66) / Math.max(1, box.width - NODE_PAD)),
          0,
        ),
      ),
    ),
  );
  const height = Math.max(box.height, lines * NODE_LINE + 18);
  return { ...box, height, row: box.row + height - box.height };
}

/** Minimum horizontal box when `scrollWhenWide` is active so labels stay spacious. */
function scrollableBox(edges: Edge[], base: Box): Box {
  const wide = {
    ...base,
    width: Math.max(base.width, SCROLL_MIN_NODE),
    column: Math.max(base.column, Math.max(base.width, SCROLL_MIN_NODE) + SCROLL_MIN_GAP),
  };
  return sized(edges, wide);
}

/** The box the map is drawn with in `avail` px: the standard one where it fits, else narrower. */
function fitted(edges: Edge[], base: Box, avail: number, scrollWhenWide?: boolean): Box | null {
  const natural = layout(edges, sized(edges, base));
  if (natural.width <= avail) return sized(edges, base);
  const columns = natural.columns;
  if (columns < 2) return null;
  if (scrollWhenWide) {
    const minScrollWidth =
      base.pad * 2 + columns * SCROLL_MIN_NODE + (columns - 1) * SCROLL_MIN_GAP;
    if (avail < minScrollWidth) return scrollableBox(edges, base);
  }
  const width = Math.floor((avail - base.pad * 2 - (columns - 1) * MIN_GAP) / columns);
  if (width < MIN_NODE) return scrollWhenWide ? scrollableBox(edges, base) : null;
  const narrow = { ...base, width: Math.min(base.width, width) };
  const column = (avail - narrow.pad * 2 - narrow.width) / (columns - 1);
  return sized(edges, { ...narrow, column: Math.min(base.column, column) });
}

function orderColumnByBarycenter(
  columnNames: string[],
  neighbors: Map<string, string[]>,
  slotOf: Map<string, number>,
) {
  const fallback = new Map(columnNames.map((name, idx) => [name, idx]));
  columnNames.sort((a, b) => {
    const aLinks = (neighbors.get(a) ?? [])
      .map((n) => slotOf.get(n))
      .filter((s): s is number => s !== undefined);
    const bLinks = (neighbors.get(b) ?? [])
      .map((n) => slotOf.get(n))
      .filter((s): s is number => s !== undefined);
    const aScore = aLinks.length
      ? aLinks.reduce((s, v) => s + v, 0) / aLinks.length
      : (fallback.get(a) ?? 0);
    const bScore = bLinks.length
      ? bLinks.reduce((s, v) => s + v, 0) / bLinks.length
      : (fallback.get(b) ?? 0);
    return aScore - bScore || (fallback.get(a) ?? 0) - (fallback.get(b) ?? 0);
  });
}

function layout(edges: Edge[], box: Box) {
  const names = [...new Set(edges.flatMap(({ from, to }) => [from, to]))];
  const out = new Map<string, string[]>();
  const inc = new Map<string, string[]>();
  function reaches(from: string, to: string) {
    const pending = [from];
    const visited = new Set<string>();
    for (const name of pending) {
      if (name === to) return true;
      if (visited.has(name)) continue;
      visited.add(name);
      pending.push(...(out.get(name) ?? []));
    }
    return false;
  }
  const loops = edges.map(({ from, to }) => {
    if (reaches(to, from)) return true;
    out.set(from, [...(out.get(from) ?? []), to]);
    inc.set(to, [...(inc.get(to) ?? []), from]);
    return false;
  });
  const depths = new Map(names.map((name) => [name, 0]));
  // Acyclic edges determine placement. Loop edges are still drawn.
  for (let pass = 0; pass < names.length; pass += 1) {
    let changed = false;
    for (const [name, targets] of out) {
      const next = (depths.get(name) ?? 0) + 1;
      for (const target of targets) {
        if ((depths.get(target) ?? 0) >= next) continue;
        depths.set(target, next);
        changed = true;
      }
    }
    if (!changed) break;
  }

  const byDepth = new Map<number, string[]>();
  for (const name of names) {
    const depth = depths.get(name) ?? 0;
    byDepth.set(depth, [...(byDepth.get(depth) ?? []), name]);
  }
  const orderedDepths = [...byDepth.keys()].sort((a, b) => a - b);
  const slotOf = new Map<string, number>();
  const refreshSlots = () => {
    for (const d of orderedDepths) {
      (byDepth.get(d) ?? []).forEach((name, idx) => slotOf.set(name, idx));
    }
  };
  refreshSlots();
  for (let sweep = 0; sweep < 3; sweep += 1) {
    for (const d of orderedDepths.slice(1)) {
      orderColumnByBarycenter(byDepth.get(d) ?? [], inc, slotOf);
      refreshSlots();
    }
    for (const d of [...orderedDepths].reverse().slice(1)) {
      orderColumnByBarycenter(byDepth.get(d) ?? [], out, slotOf);
      refreshSlots();
    }
  }

  const maxSlots = Math.max(1, ...[...byDepth.values()].map((list) => list.length));
  // Preserve `names` insertion order on the `nodes` Map while placing nodes by barycenter slot.
  const nodes = new Map(
    names.map((name) => {
      const depth = depths.get(name) ?? 0;
      const slot = slotOf.get(name) ?? 0;
      return [name, { x: box.pad + depth * box.column, y: box.pad + slot * box.row }] as const;
    }),
  );
  return {
    nodes,
    depths,
    loops,
    columns: byDepth.size,
    width: box.pad * 2 + (byDepth.size - 1) * box.column + box.width,
    height: box.pad * 2 + (maxSlots - 1) * box.row + box.height,
  };
}

type CurveSpec = {
  path: string;
  p0: Point;
  c1: Point;
  c2: Point;
  p1: Point;
  arcPeakY?: number;
};

function cubicPoint({ p0, c1, c2, p1 }: CurveSpec, t: number): Point {
  const mt = 1 - t;
  return {
    x: mt * mt * mt * p0.x + 3 * mt * mt * t * c1.x + 3 * mt * t * t * c2.x + t * t * t * p1.x,
    y: mt * mt * mt * p0.y + 3 * mt * mt * t * c1.y + 3 * mt * t * t * c2.y + t * t * t * p1.y,
  };
}

function insideAnyNode(pt: Point, nodes: Map<string, Point>, box: Box): boolean {
  for (const node of nodes.values()) {
    if (
      pt.x >= node.x - BADGE_RADIUS - 2 &&
      pt.x <= node.x + box.width + BADGE_RADIUS + 2 &&
      pt.y >= node.y - BADGE_RADIUS - 2 &&
      pt.y <= node.y + box.height + BADGE_RADIUS + 2
    ) {
      return true;
    }
  }
  return false;
}

function pickBadgePoint(
  spec: CurveSpec,
  placed: Point[],
  nodes: Map<string, Point>,
  box: Box,
): Point {
  const candidates = BADGE_T_STEPS.map((t) => cubicPoint(spec, t));
  const clear = candidates.filter((pt) => !insideAnyNode(pt, nodes, box));
  const pool = clear.length ? clear : candidates;
  const spaced = pool.find((pt) =>
    placed.every((other) => Math.hypot(pt.x - other.x, pt.y - other.y) >= BADGE_CLEARANCE),
  );
  if (spaced) return spaced;
  let best = pool[0] ?? cubicPoint(spec, 0.5);
  let bestMin = -1;
  for (const pt of pool) {
    const minDist = placed.length
      ? Math.min(...placed.map((other) => Math.hypot(pt.x - other.x, pt.y - other.y)))
      : Infinity;
    if (minDist > bestMin) {
      bestMin = minDist;
      best = pt;
    }
  }
  return best;
}

type SkipArc = { targetY: number; controlY: number };

function skipArc(
  fromDepth: number,
  toDepth: number,
  y1: number,
  y2: number,
  depths: Map<string, number>,
  nodes: Map<string, Point>,
  box: Box,
): SkipArc | null {
  if (toDepth - fromDepth <= 1) return null;
  const lo = Math.min(y1, y2) - 10;
  const hi = Math.max(y1, y2) + 10;
  const intermediate: Point[] = [];
  for (const [name, point] of nodes) {
    const d = depths.get(name) ?? 0;
    if (d > fromDepth && d < toDepth) intermediate.push(point);
  }
  if (!intermediate.some((p) => p.y <= hi && p.y + box.height >= lo)) return null;
  const topBlock = Math.min(...intermediate.map((p) => p.y));
  const bottomBlock = Math.max(...intermediate.map((p) => p.y + box.height));
  const controlFor = (targetY: number) => (targetY - 0.125 * (y1 + y2)) / 0.75;
  const aboveTarget = topBlock - 28;
  const aboveControl = controlFor(aboveTarget);
  if (aboveTarget >= 14 && aboveControl >= 8) {
    return { targetY: aboveTarget, controlY: aboveControl };
  }
  const belowTarget = bottomBlock + 28;
  return { targetY: belowTarget, controlY: controlFor(belowTarget) };
}

function edgeCurve(
  from: Point,
  to: Point,
  loopDepth: number,
  outOffset: number,
  inOffset: number,
  arc: SkipArc | null,
  box: Box,
): CurveSpec {
  if (loopDepth > 0) {
    const x = from.x + box.width / 2 - 25;
    const dest = to.x + box.width / 2 + 25;
    const y = from.y + box.height;
    const end = to.y + box.height;
    const p0 = { x, y };
    const p1 = { x: dest, y: end };
    const c1 = { x, y: loopDepth };
    const c2 = { x: dest, y: loopDepth };
    return {
      path: `M${String(x)},${String(y)} V${String(loopDepth)} H${String(dest)} V${String(end)}`,
      p0,
      c1,
      c2,
      p1,
    };
  }
  const x = from.x + box.width;
  const y = from.y + box.height / 2 + outOffset;
  const end = to.y + box.height / 2 + inOffset;
  const mid = (x + to.x) / 2;
  if (arc !== null) {
    const c1 = { x: x + (to.x - x) * 0.25, y: arc.controlY };
    const c2 = { x: x + (to.x - x) * 0.75, y: arc.controlY };
    return {
      path: `M${String(x)},${String(y)} C${String(c1.x)},${String(c1.y)} ${String(c2.x)},${String(c2.y)} ${String(to.x)},${String(end)}`,
      p0: { x, y },
      c1,
      c2,
      p1: { x: to.x, y: end },
      arcPeakY: arc.targetY,
    };
  }
  return {
    path: `M${String(x)},${String(y)} C${String(mid)},${String(y)} ${String(mid)},${String(end)} ${String(to.x)},${String(end)}`,
    p0: { x, y },
    c1: { x: mid, y },
    c2: { x: mid, y: end },
    p1: { x: to.x, y: end },
  };
}

type DiagramProps = {
  edges: Edge[];
  evidenceInDrawer?: boolean;
  compactKey?: boolean;
  scrollWhenWide?: boolean;
};

/** The map at the width its box has; when `scrollWhenWide`, wide DAGs stay readable in horizontal scroll. */
function EdgeDiagram(props: DiagramProps) {
  const base = props.compactKey ? COMPACT : STANDARD;
  const natural = layout(props.edges, sized(props.edges, base)).width;
  return (
    <Measured fallback={natural}>
      {(avail) => (
        <EdgeFigure
          {...props}
          avail={avail}
          box={fitted(props.edges, base, avail, props.scrollWhenWide)}
        />
      )}
    </Measured>
  );
}

function EdgeFigure({
  edges,
  evidenceInDrawer,
  compactKey,
  scrollWhenWide,
  avail,
  box,
}: DiagramProps & { avail: number; box: Box | null }) {
  const arrow = useId();
  const shape = box ?? STANDARD;
  const { nodes, depths, width, height, loops } = layout(edges, shape);
  const listed = box === null;
  const types = [...new Set(edges.map((edge) => edge.type))];
  const dash = (type: string, index: number) =>
    DASHES[(compactKey ? (STRESS_TYPES.get(type.toLowerCase()) ?? index) : index) % DASHES.length];
  const arcs = loops.filter(Boolean).length;

  const outIndices = new Map<number, number>();
  const outCounts = new Map<string, number>();
  const inIndices = new Map<number, number>();
  const inCounts = new Map<string, number>();
  for (const [index, edge] of edges.entries()) {
    if (loops[index]) continue;
    const outIdx = outCounts.get(edge.from) ?? 0;
    outIndices.set(index, outIdx);
    outCounts.set(edge.from, outIdx + 1);
    const inIdx = inCounts.get(edge.to) ?? 0;
    inIndices.set(index, inIdx);
    inCounts.set(edge.to, inIdx + 1);
  }

  let loopPosition = 0;
  let maxBottom = height;
  const placedBadges: Point[] = [];
  const routes = [];
  for (const [index, edge] of edges.entries()) {
    const from = nodes.get(edge.from);
    const to = nodes.get(edge.to);
    if (!from || !to) continue;
    const outCount = outCounts.get(edge.from) ?? 1;
    const outOrder = outIndices.get(index) ?? 0;
    const outSpread = Math.min(14, (shape.height - 20) / Math.max(1, outCount));
    const outOffset = (outOrder - (outCount - 1) / 2) * outSpread;

    const inCount = inCounts.get(edge.to) ?? 1;
    const inOrder = inIndices.get(index) ?? 0;
    const inSpread = Math.min(14, (shape.height - 20) / Math.max(1, inCount));
    const inOffset = (inOrder - (inCount - 1) / 2) * inSpread;

    if (loops[index]) loopPosition += 1;
    const arc = loops[index]
      ? null
      : skipArc(
          depths.get(edge.from) ?? 0,
          depths.get(edge.to) ?? 0,
          from.y + shape.height / 2 + outOffset,
          to.y + shape.height / 2 + inOffset,
          depths,
          nodes,
          shape,
        );
    const spec = edgeCurve(
      from,
      to,
      loops[index] ? height + loopPosition * 24 - 15 : 0,
      outOffset,
      inOffset,
      arc,
      shape,
    );
    if (spec.arcPeakY !== undefined) maxBottom = Math.max(maxBottom, spec.arcPeakY + 24);
    const badge = loops[index]
      ? { x: (spec.p0.x + spec.p1.x) / 2, y: height + loopPosition * 24 - 15 }
      : pickBadgePoint(spec, placedBadges, nodes, shape);
    placedBadges.push(badge);
    routes.push({ edge, index, route: { path: spec.path, x: badge.x, y: badge.y } });
  }

  const svg = !listed && (
    <svg
      width={width}
      height={Math.max(height + arcs * 30, maxBottom)}
      className="block max-w-none"
      role="img"
      aria-label="Directed relationship graph. The connection key gives the exact wording."
    >
      <defs>
        <marker
          id={arrow}
          markerWidth="8"
          markerHeight="8"
          refX="8"
          refY="4"
          orient="auto"
          viewBox="0 0 8 8"
        >
          <path d="M0 0L8 4L0 8Z" fill="var(--color-text-secondary)" />
        </marker>
      </defs>
      {routes.map(({ edge, index, route }) => {
        return (
          <g key={index} data-map-edge={index + 1}>
            <title>
              {edge.from} → {edge.to} · {edge.type} · {edge.relationship}
            </title>
            <path
              d={route.path}
              fill="none"
              stroke="var(--color-text-secondary)"
              strokeWidth="1.5"
              strokeDasharray={dash(edge.type, types.indexOf(edge.type))}
              markerEnd={`url(#${arrow})`}
            />
            <circle
              cx={route.x}
              cy={route.y}
              r={BADGE_RADIUS}
              fill="var(--color-surface-card)"
              stroke="var(--color-border-control)"
            />
            <text
              x={route.x}
              y={route.y}
              textAnchor="middle"
              dominantBaseline="central"
              className="fill-text-primary text-caption"
            >
              {index + 1}
            </text>
          </g>
        );
      })}
      {[...nodes].map(([name, { x, y }]) => (
        <g key={name} data-map-node={name}>
          <title>{name}</title>
          <foreignObject x={x} y={y} width={shape.width} height={shape.height}>
            <div className="flex h-full items-center justify-center rounded-ds-md border border-border-control bg-surface-card px-2.5 py-1.5 text-center text-small leading-snug font-semibold break-words text-text-primary">
              <span>{name}</span>
            </div>
          </foreignObject>
        </g>
      ))}
    </svg>
  );

  const needsScroll = Boolean(scrollWhenWide && svg && width > avail);
  return (
    <div className="@container grid grid-cols-1 gap-4">
      {svg &&
        (needsScroll ? (
          <div
            role="region"
            aria-label="Scrollable relationship graph"
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            tabIndex={0}
            className="w-full min-w-0 overflow-x-auto pb-1 outline-focus-ring focus-visible:outline-2"
          >
            {svg}
          </div>
        ) : (
          svg
        ))}
      {compactKey && !listed && (
        <ul
          aria-label="Edge types"
          className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-text-secondary"
        >
          {types.map((type, index) => (
            <li key={type} className="flex items-center gap-1.5">
              <svg aria-hidden="true" width="24" height="8">
                <path
                  d="M0 4H24"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeDasharray={dash(type, index)}
                />
              </svg>
              {type}
            </li>
          ))}
        </ul>
      )}
      <ol
        aria-label="Connection key"
        className={`grid list-decimal gap-x-8 gap-y-2 pl-5 text-small ${compactKey ? "@2xl:grid-cols-2" : ""}`}
      >
        {edges.map(({ from, relationship, type, to, evidence }, index) => (
          <li key={index}>
            {(!compactKey || listed) && (
              <p>
                <strong>{from}</strong> → <strong>{to}</strong> · {type}
              </p>
            )}
            <p className="text-text-secondary">
              {relationship}
              {compactKey ? ` · ${type}` : evidenceInDrawer ? "" : ` · ${evidence}`}
            </p>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function edgeMap(
  table: SourceTable,
  {
    compactKey,
    scrollWhenWide,
    refuse = () => null,
  }: { compactKey?: boolean; scrollWhenWide?: boolean; refuse?: Refuse } = {},
) {
  if (table.headers.join("\0") !== MAP.join("\0"))
    return refuse("its table does not have the columns of a map");
  const edges = table.rows.flatMap(
    ([from = "", relationship = "", type = "", to = "", evidence = ""]) =>
      [from, to, type, relationship].some((value) => !value || STATED_GAP_EXACT.test(value))
        ? []
        : [{ from, relationship, type, to, evidence }],
  );
  if (!table.rows.length) return refuse("its table lists no link");
  if (edges.length !== table.rows.length)
    return refuse("a link in its table lacks its start, end, type or relationship");
  return (
    <EdgeDiagram
      edges={edges}
      evidenceInDrawer={table.evidenceInDrawer}
      compactKey={compactKey}
      scrollWhenWide={scrollWhenWide}
    />
  );
}
