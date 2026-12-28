import path from "node:path";
import type { OutputEntry } from "../../publishedReport";
import { fixtureEntry } from "./markdown.fixture";

type Fields = Pick<OutputEntry["output"], "charts" | "chartGaps" | "events" | "maps">;

// What the store's `reader_fields` (apps/issuer-library/credit_os/handoff_fields.py) publishes
// for the current synthetic proof handoffs, including their authored lead lines.
const STORE: Record<string, Fields> = {
  "CP-1": {
    charts: [
      { title: "Leverage", table: 10, unit: "x", columns: [1, 2], rows: [0, 1] },
      { title: "Interest cover", table: 17, unit: "x", columns: [1], rows: [0, 1] },
      { title: "Liquidity", table: 24, unit: "US$m", columns: [1, 2], rows: [0, 1] },
      { title: "Debt maturities", table: 31, unit: "US$m", columns: [1], rows: [0, 1, 2] },
      { title: "Revenue and EBITDA", table: 136, unit: "US$m", columns: [1, 2], rows: [0, 1] },
      {
        title: "Debt stack",
        table: 143,
        kind: "stack",
        label: 0,
        rank: 1,
        secured: 2,
        amount: 3,
        leverage: 4,
        unit: "US$m",
        columns: [3, 4],
      },
      {
        title: "EBITDA bridge",
        table: 151,
        unit: "US$m",
        columns: [1],
        kind: "waterfall",
        amount: 1,
      },
    ],
  },
  "CP-1A": {
    events: [{ lane: "Issuer history", table: 43, gap: null }],
    maps: [
      { name: "ownership and control", table: 52, gap: null },
      { name: "operating model to credit", table: 58, gap: null },
    ],
  },
  "CP-2": { maps: [{ name: "credit-risk transmission", table: 31, gap: null }] },
  "CP-2A": { maps: [{ name: "stress scenario", table: 26, gap: null }] },
  "CP-2D": {
    charts: [
      {
        title: "Liquidity bridge",
        table: 26,
        unit: "US$m",
        columns: [1],
        kind: "waterfall",
        amount: 1,
      },
    ],
    events: [{ lane: "Financing", table: 35, gap: null }],
  },
  "CP-2E": { events: [{ lane: "Hedges", table: 26, gap: null }] },
  "CP-2G": {},
  "CP-3": { events: [{ lane: "Instruments", table: 44, gap: null }] },
  "CP-3C": {
    charts: [{ title: "Refinancing need", table: 26, unit: "US$m", columns: [1, 2] }],
    events: [{ lane: "Refinancing", table: 33, gap: null }],
  },
  "CP-4": {
    charts: [
      {
        title: "Covenant headroom",
        table: 32,
        kind: "bullet",
        direction: 4,
        label: [0],
        threshold: 1,
        current: 2,
        headroom: 3,
        unit: "",
        columns: [1, 2],
      },
    ],
    events: [{ lane: "Legal", table: 59, gap: null }],
    maps: [
      { name: "legal entities", table: 68, gap: null },
      { name: "intercreditor", table: 74, gap: null },
    ],
  },
  "CP-DR": { events: [{ lane: "Research catalysts", table: 26, gap: null }] },
};

/** For tests only: the repository's synthetic proof handoff of `module` (proof/handoffs), as published. */
export function proofHandoff(module: keyof typeof STORE, fields: Partial<Fields> = {}) {
  const file = path.resolve(
    import.meta.dirname,
    "../../../../../../proof/handoffs",
    `${module}.md`,
  );
  return fixtureEntry(module, file, { ...STORE[module], ...fields });
}
