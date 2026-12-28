import type { CreditPath } from "@/components/path/CreditFlow";
import type { Edge } from "./read";

type Evidence = CreditPath["links"][number];
const EVIDENCE = new Map<string, Evidence>([
  ["management language", "Management language"],
  ["documentary fact", "Documentary fact"],
  ["analyst interpretation", "Analyst interpretation"],
]);

/**
 * Join only written edges through their stored identity, each path ending where the map ends. The
 * map's shape has no field that states a side, and no wording is read for one (D212). Edges in no
 * path are returned for their own list.
 */
export function businessOperating(edges: readonly Edge[]) {
  const paths: CreditPath[] = [];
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
      if (!link || outgoing.has(target) || target === from || target === middle) continue;
      paths.push({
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
  return { paths, remaining: edges.filter((edge) => !used.has(edge.line)) };
}
