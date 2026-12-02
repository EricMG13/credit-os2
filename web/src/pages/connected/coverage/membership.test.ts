import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { groupOf, filterRows, rowsOf, type Reply, type Row } from "./model";
import { filtersOf, type ScreenRecord } from "./screens";

/**
 * R17-24: the shared membership answer key. The cases file is read from the repository; its
 * expected members are written by hand from the rulings, never computed here.
 */
type Case = {
  name: string;
  periodGroup?: string | null;
  reply: Reply;
  filters: Partial<ScreenRecord["filters"]>;
  members: string[];
};
/** Vitest runs from `web/`, so the repository root is its parent. */
const FILE = resolve(process.cwd(), "../tests/fixtures/coverage/membership.cases.json");
const { cases } = JSON.parse(readFileSync(FILE, "utf8")) as { cases: Case[] };

const BASE: ScreenRecord["filters"] = {
  rating: null,
  sector: [],
  tenor: [],
  ranges: {},
  trend: null,
  pathway: [],
  state: [],
  news7d: false,
};

/** The rows of the case's period group; with none, one row per issuer (no filter here reads the group). */
function rowsFor(data: Reply, periodGroup: string | null | undefined): Row[] {
  const group = groupOf(data.periodGroups, periodGroup ?? null);
  if (group) return rowsOf(data, group);
  return data.issuers.map((issuer) => ({
    issuer,
    member: { issuer: issuer.key, name: issuer.name, period: "", end: "" },
    facts: new Map(),
  }));
}

describe("R17-24: the page's filterRows over membership.cases.json", () => {
  it("reads every case of the file", () => {
    expect(cases.length).toBeGreaterThanOrEqual(12);
  });
  it.each(cases.map((item) => [item.name, item] as const))("%s", (_name, item) => {
    const record = { filters: { ...BASE, ...item.filters } } as ScreenRecord;
    const rows = rowsFor(item.reply, item.periodGroup);
    const kept = filterRows(item.reply, rows, filtersOf(record, "")).map((row) => row.issuer.key);
    expect(kept.sort()).toEqual([...item.members].sort());
  });
});
