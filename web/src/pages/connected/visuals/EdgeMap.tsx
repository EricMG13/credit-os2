import { useId } from "react";
import { Measured, wrap } from "../report/leads/kit/marks";
import { STATED_GAP_EXACT } from "../statedGap";
import type { Refuse, SourceTable } from "./visualData";

const MAP = ["From", "Relationship", "Edge type", "To", "Evidence"];
const STANDARD = { width: 170, height: 64, column: 320, row: 104, pad: 20 };
const COMPACT = { width: 132, height: 64, column: 186, row: 84, pad: 12 };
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
// columns; a map that does not fit at those is listed instead of drawn (the connection key).
const MIN_NODE = 112;
const MIN_GAP = 40;
const NODE_TEXT = 14;
const NODE_LINE = 22;
const NODE_PAD = 18;

/** The box with its height grown for the longest name, so no name is clamped. */
function sized(edges: Edge[], box: Box): Box {
  const lines = Math.max(
    1,
    ...edges.flatMap(({ from, to }) =>
      [from, to].map((name) =>
        wrap(name, box.width - NODE_PAD, NODE_TEXT).reduce(
          (sum, line) =>
            sum + Math.ceil((line.length * NODE_TEXT * 0.6) / Math.max(1, box.width - NODE_PAD)),
          0,
        ),
      ),
    ),
  );
  const height = Math.max(box.height, lines * NODE_LINE + 10);
  return { ...box, height, row: box.row + height - box.height };
}

/** The box the map is drawn with in `avail` px: the standard one where it fits, else narrower. */
function fitted(edges: Edge[], base: Box, avail: number): Box | null {
  const natural = layout(edges, sized(edges, base));
  if (natural.width <= avail) return sized(edges, base);
  const columns = natural.columns;
  if (columns < 2) return null;
  const width = Math.floor((avail - base.pad * 2 - (columns - 1) * MIN_GAP) / columns);
  if (width < MIN_NODE) return null;
  const narrow = { ...base, width: Math.min(base.width, width) };
  const column = (avail - narrow.pad * 2 - narrow.width) / (columns - 1);
  return sized(edges, { ...narrow, column: Math.min(base.column, column) });
}

function layout(edges: Edge[], box: Box) {
  const names = [...new Set(edges.flatMap(({ from, to }) => [from, to]))];
  const out = new Map<string, string[]>();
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
  const slots = new Map<number, number>();
  const nodes = new Map(
    names.map((name) => {
      const depth = depths.get(name) ?? 0;
      const slot = slots.get(depth) ?? 0;
      slots.set(depth, slot + 1);
      return [name, { x: box.pad + depth * box.column, y: box.pad + slot * box.row }] as const;
    }),
  );
  return {
    nodes,
    loops,
    columns: slots.size,
    width: box.pad * 2 + (slots.size - 1) * box.column + box.width,
    height: box.pad * 2 + (Math.max(...slots.values()) - 1) * box.row + box.height,
  };
}

function edgePath(from: Point, to: Point, loopDepth: number, offset: number, box: Box) {
  if (loopDepth > 0) {
    const x = from.x + box.width / 2 - 25;
    const dest = to.x + box.width / 2 + 25;
    const y = from.y + box.height;
    const end = to.y + box.height;
    return {
      path: `M${String(x)},${String(y)} V${String(loopDepth)} H${String(dest)} V${String(end)}`,
      x: (x + dest) / 2,
      y: loopDepth,
    };
  }
  const x = from.x + box.width;
  const y = from.y + box.height / 2 + offset;
  const end = to.y + box.height / 2 + offset;
  const mid = (x + to.x) / 2;
  return {
    path: `M${String(x)},${String(y)} C${String(mid)},${String(y)} ${String(mid)},${String(end)} ${String(to.x)},${String(end)}`,
    x: mid,
    y: (y + end) / 2,
  };
}

type DiagramProps = { edges: Edge[]; evidenceInDrawer?: boolean; compactKey?: boolean };

/** The map at the width its box has: it never scrolls sideways, and lists itself when it cannot fit. */
function EdgeDiagram(props: DiagramProps) {
  const base = props.compactKey ? COMPACT : STANDARD;
  const natural = layout(props.edges, sized(props.edges, base)).width;
  return (
    <Measured fallback={natural}>
      {(avail) => <EdgeFigure {...props} box={fitted(props.edges, base, avail)} />}
    </Measured>
  );
}

function EdgeFigure({
  edges,
  evidenceInDrawer,
  compactKey,
  box,
}: DiagramProps & { box: Box | null }) {
  const arrow = useId();
  const shape = box ?? STANDARD;
  const { nodes, width, height, loops } = layout(edges, shape);
  const listed = box === null;
  const types = [...new Set(edges.map((edge) => edge.type))];
  const dash = (type: string, index: number) =>
    DASHES[(compactKey ? (STRESS_TYPES.get(type.toLowerCase()) ?? index) : index) % DASHES.length];
  const arcs = loops.filter(Boolean).length;
  const pairSizes = new Map<string, number>();
  for (const edge of edges) {
    const pair = JSON.stringify([edge.from, edge.to]);
    pairSizes.set(pair, (pairSizes.get(pair) ?? 0) + 1);
  }
  const pairPositions = new Map<string, number>();
  let loopPosition = 0;
  const routes = [];
  for (const [index, edge] of edges.entries()) {
    const from = nodes.get(edge.from);
    const to = nodes.get(edge.to);
    if (!from || !to) continue;
    const pair = JSON.stringify([edge.from, edge.to]);
    const order = pairPositions.get(pair) ?? 0;
    pairPositions.set(pair, order + 1);
    const count = pairSizes.get(pair) ?? 1;
    const separation = Math.min(20, (shape.height - 12) / count);
    if (loops[index]) loopPosition += 1;
    const route = edgePath(
      from,
      to,
      loops[index] ? height + loopPosition * 24 - 15 : 0,
      (order - (count - 1) / 2) * separation,
      shape,
    );
    routes.push({ edge, index, route });
  }
  return (
    <div className="@container grid grid-cols-1 gap-4">
      {!listed && (
        <svg
          width={width}
          height={height + arcs * 30}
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
                  r="9"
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
                <div className="flex h-full items-center justify-center rounded-ds-md border border-border-control bg-surface-card px-2 text-center text-small font-semibold break-words text-text-primary">
                  <span>{name}</span>
                </div>
              </foreignObject>
            </g>
          ))}
        </svg>
      )}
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
  { compactKey, refuse = () => null }: { compactKey?: boolean; refuse?: Refuse } = {},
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
    <EdgeDiagram edges={edges} evidenceInDrawer={table.evidenceInDrawer} compactKey={compactKey} />
  );
}
