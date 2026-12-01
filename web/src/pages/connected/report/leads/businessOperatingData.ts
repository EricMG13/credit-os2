import type { CreditPath } from "@/components/path/CreditFlow";
import type { Edge } from "./read";

type Evidence = CreditPath["links"][number];
type Lane = "supports" | "pressures";

const EVIDENCE = new Map<string, Evidence>([
  ["management language", "Management language"],
  ["documentary fact", "Documentary fact"],
  ["analyst interpretation", "Analyst interpretation"],
]);

const SUPPORT =
  /^(?:supports?|strengthens?|improves?) (?:credit resilience|debt[- ]service (?:capacity|resilience)|(?:cash[- ]flow )?durability)\b/i;
const PRESSURE =
  /^(?:disruption can delay|makes? .{1,70} harder to absorb|weakens? (?:credit|resilience)|reduces? .{0,40}cushion|raises? .{0,50}risk)\b/i;
const NEGATED = /\b(?:no evidence|does not|not established|unproven|only if|unless)\b/i;

function lane(edge: Edge): Lane | null {
  const text = edge.relationship;
  if (NEGATED.test(text)) return null;
  const supports = SUPPORT.test(text);
  const pressures = PRESSURE.test(text);
  return supports === pressures ? null : supports ? "supports" : "pressures";
}

/** Join only written edges through their stored identity. Unclassified edges retain their own table. */
export function businessOperating(edges: readonly Edge[]) {
  const paths: Record<Lane, CreditPath[]> = { supports: [], pressures: [] };
  const used = new Set<number>();
  const outgoing = new Map<string, Edge[]>();
  for (const edge of edges) {
    const id = edge.key ?? edge.from;
    const next = outgoing.get(id) ?? [];
    next.push(edge);
    outgoing.set(id, next);
  }
  for (const first of edges) {
    const source = EVIDENCE.get(first.type.toLowerCase());
    if (!source) continue;
    const from = first.key ?? first.from;
    const middle = first.toKey ?? first.to;
    if (from === middle) continue;
    for (const second of outgoing.get(middle) ?? []) {
      const target = second.toKey ?? second.to;
      const link = EVIDENCE.get(second.type.toLowerCase());
      const direction = lane(second);
      if (!link || !direction || target === from || target === middle) continue;
      paths[direction].push({
        nodes: [first.from, first.to, second.to],
        links: [source, link],
        details: [
          { line: first.line, text: first.relationship },
          { line: second.line, text: second.relationship },
        ],
      });
      used.add(first.line);
      used.add(second.line);
    }
  }
  return { ...paths, remaining: edges.filter((edge) => !used.has(edge.line)) };
}
