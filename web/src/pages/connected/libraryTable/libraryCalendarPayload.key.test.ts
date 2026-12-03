/**
 * Answer key for the Library's Next event payload (S5 T5a, ruling C-D3-2). The implementer does not
 * edit this file. It sits in web/src/pages/connected/libraryTable/.
 *
 * `reduce` below is the frozen selection rule (written in test_library_calendar_payload_answer_key.py)
 * written here independently of production code; it builds the payload Python's `calendar_payload`
 * returns for one run. The expected value is, for every run, with the real reader:
 * `nextDatedEvent(full) === nextDatedEvent(rebuilt)`, where the snapshot is rebuilt both by this
 * file's own `rebuild` and by the production `calendarSnapshot(runKey, payload)`.
 *
 * K5b amendment (key-phase-b.md, 2026-12-02): the first level-3 section with blocks (D) is kept
 * verbatim and the sections before it as heading/level skeletons, because `blocked()`
 * (publishedReport.ts 671-680) reads them; without them `nextDatedEvent` changes.
 */
import { describe, expect, it } from "vitest";
import type { Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { nextDatedEvent } from "../libraryRows/nextEvent";
import { calendarSnapshot, type CalendarPayload } from "./calendarPayload";

type RowT = { line: number; cells: string[] };
type TableT = { type: "table"; line: number; headers: string[]; rows: RowT[] };
type TextT = { type: "text"; line: number; end: number; text: string };
type BlockT = TableT | TextT;
type SectionT = { heading: string; level: number; line: number; blocks: BlockT[] };
type DescriptorT = { table: number; lane: string; gap: string | null };
type OutputT = {
  id: string;
  run?: string;
  module: string;
  label: string;
  href: string;
  sha256: string;
  summary: { bottomLine: string; confidence: string; limitation: string; line: number };
  charts: { table: number }[];
  events?: DescriptorT[];
  parseError?: string;
  state?: { established: boolean; declared?: string };
};
type ModuleT = { outputs: string[]; default: string | null };
type RunT = {
  folder: string;
  issuerKey: string;
  title: string;
  asOf: string | null;
  pathway: string;
  modules: Record<string, ModuleT>;
};
type Workspace = {
  runs: Record<string, RunT>;
  outputs: Record<string, OutputT>;
  handoffs: Record<string, SectionT[]>;
};
/** The payload `calendar_payload` returns (frozen shape). */
type Payload = {
  folder: string;
  asOf: string | null;
  pathway: string | null;
  modules: Record<string, ModuleT>;
  outputs: Record<
    string,
    {
      id: string;
      module: string;
      sha256: string;
      state?: { established: boolean };
      events: DescriptorT[];
    }
  >;
  handoffs: Record<string, SectionT[]>;
};

const A = "a".repeat(64);
const B = "b".repeat(64);
const C = "c".repeat(64);
const D = "d".repeat(64);
const E = "e".repeat(64);
const F = "f".repeat(64);
const G = "1".repeat(64);
const H = "2".repeat(64);
const I = "3".repeat(64);
const J = "4".repeat(64);

const text = (line: number, body: string): TextT => ({ type: "text", line, end: line, text: body });
const table = (line: number, headers: string[], ...rows: string[][]): TableT => ({
  type: "table",
  line,
  headers,
  rows: rows.map((cells, i) => ({ line: line + 2 + i, cells })),
});
const events = (line: number, ...rows: string[][]) => table(line, EVENT_HEADERS, ...rows);
const section = (heading: string, level: number, line: number, ...blocks: BlockT[]): SectionT => ({
  heading,
  level,
  line,
  blocks,
});

const NORTHBRIDGE = [
  "2025-03-31",
  "day",
  "2024-11-07",
  "Synthetic note",
  "Scheduled — matures",
  "Filing p.1",
  "Wall",
];
const HISTORICAL = [
  "2024-06-30",
  "day",
  "2024-07-01",
  "Notes issued",
  "Historical — Published",
  "Filing p.2",
  "Cost",
];
const EARLIER = [
  "2025-02-10",
  "day",
  "2024-12-01",
  "Revolver review",
  "Scheduled — Contract",
  "Filing p.3",
  "Rating",
];
const LEAK = [
  "2025-01-20",
  "day",
  "2024-12-01",
  "Leaked event",
  "Scheduled — Contract",
  "Filing p.4",
  "Wall",
];
const UNPLACED = [
  "mid-2027",
  "day",
  "2024-12-01",
  "Refinancing window",
  "Scheduled — Contract",
  "x",
  "Wall",
];

const out = (
  id: string,
  run: string,
  module: string,
  sha: string,
  over: Partial<OutputT> = {},
): OutputT => ({
  id,
  run,
  module,
  label: `Label ${id}`,
  href: `/o/${id}`,
  sha256: sha,
  summary: { bottomLine: "b", confidence: "c", limitation: "l", line: 3 },
  charts: [{ table: 90 }],
  ...over,
});
const wall = (table: number, gap: string | null = null): DescriptorT => ({
  table,
  lane: "Wall",
  gap,
});
const bottom = (body = "Credit view.\nBasis: filing.") =>
  section("Bottom line", 3, 5, text(6, body));
const bulk = () => [
  section("Key findings", 3, 8, text(9, "X".repeat(400))),
  section("Sources", 2, 80, text(81, "files")),
];

const mod = (ids: string[], def: string | null = ids[0] ?? null): ModuleT => ({
  outputs: ids,
  default: def,
});

function fullSnapshot(): Snapshot {
  const runs: Record<string, RunT> = {};
  const outputs: Record<string, OutputT> = {};
  const handoffs: Record<string, SectionT[]> = {};
  const add = (
    key: string,
    folder: string,
    modules: Record<string, ModuleT>,
    outs: OutputT[],
    hands: Record<string, SectionT[]>,
    over: Partial<RunT> = {},
  ) => {
    runs[key] = {
      folder,
      issuerKey: folder,
      title: folder,
      asOf: "2025-01-15",
      pathway: "credit_snapshot",
      modules,
      ...over,
    };
    for (const o of outs) outputs[o.id] = o;
    Object.assign(handoffs, hands);
  };
  // 1. Northbridge: an upcoming Scheduled event after a decider, with prose and a chart around it.
  add(
    "nb",
    "northbridge",
    { "CP-2D": mod(["nb/liq.md"]) },
    [
      out("nb/liq.md", "nb", "CP-2D", A, {
        events: [wall(20)],
        state: { established: true, declared: "x" },
      }),
    ],
    {
      [A]: [
        section("Front matter", 1, 1, text(2, "front")),
        section("Findings", 2, 3, text(4, "intro")),
        bottom(),
        ...bulk(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE, HISTORICAL), text(24, "note")),
        section("Chart data: L", 3, 28, table(30, ["Period", "Value"], ["2024", "1"])),
      ],
    },
  );
  // 2. Historical only -> "none".
  add(
    "hist",
    "hist-run",
    { "CP-2D": mod(["h/liq.md"]) },
    [out("h/liq.md", "hist", "CP-2D", B, { events: [wall(20)] })],
    {
      [B]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, HISTORICAL)),
      ],
    },
  );
  // 3. Not assessable bottom line: rows are withheld, a stated gap stays.
  add(
    "na",
    "na-run",
    { "CP-2D": mod(["n/liq.md"]) },
    [out("n/liq.md", "na", "CP-2D", C, { events: [wall(20)] })],
    {
      [C]: [
        section("Findings", 2, 1),
        bottom("Not assessable: no inputs."),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
  );
  add(
    "nagap",
    "nagap-run",
    { "CP-2D": mod(["g/liq.md"]) },
    [out("g/liq.md", "nagap", "CP-2D", D, { events: [wall(20, "No dated events found.")] })],
    {
      [D]: [
        section("Findings", 2, 1),
        bottom("Not assessable: no inputs."),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
  );
  // 4. established === false with no Bottom line decider.
  add(
    "est",
    "est-run",
    { "CP-2D": mod(["e/liq.md"]) },
    [out("e/liq.md", "est", "CP-2D", E, { events: [wall(20)], state: { established: false } })],
    {
      [E]: [
        section("Findings", 2, 1),
        section("Key findings", 3, 2, text(3, "k")),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
  );
  // 5. Event table before the decider, at level 2 (a context section kept without its prose).
  add(
    "early",
    "early-run",
    { "CP-2D": mod(["y/liq.md"]) },
    [out("y/liq.md", "early", "CP-2D", F, { events: [wall(5)] })],
    {
      [F]: [
        section("Events: Wall", 2, 4, events(5, NORTHBRIDGE), text(9, "p")),
        section("Findings", 2, 12),
        bottom(),
        ...bulk(),
      ],
    },
  );
  // 6. Two tables on one line: a gap, whatever section holds the second.
  add(
    "dup",
    "dup-run",
    { "CP-2D": mod(["d/liq.md"]) },
    [out("d/liq.md", "dup", "CP-2D", G, { events: [wall(20)] })],
    {
      [G]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
        section("Appendix", 2, 60, table(20, ["O", "T"], ["x", "y"])),
      ],
    },
  );
  // 7. A non-default output with an upcoming event must not leak; the default is historical.
  add(
    "nondef",
    "nondef-run",
    { "CP-2D": mod(["o/old.md", "o/new.md"], "o/new.md") },
    [
      out("o/old.md", "nondef", "CP-2D", H, { events: [wall(20)] }),
      out("o/new.md", "nondef", "CP-2D", I, { events: [wall(20)] }),
    ],
    {
      [H]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
      [I]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, HISTORICAL)),
      ],
    },
  );
  // 8. Two modules: an unreadable output, a non-event output, an output of another run, and the
  //    earliest of two upcoming events across modules.
  add(
    "multi",
    "multi-run",
    {
      "CP-1": mod(["m/parse.md"]),
      "CP-2": mod(["m/prose.md"]),
      "CP-3": mod(["m/other.md"]),
      "CP-2D": mod(["m/liq.md"]),
      "CP-4": mod(["m/cost.md"]),
    },
    [
      out("m/parse.md", "multi", "CP-1", J, { events: [wall(20)], parseError: "bad" }),
      out("m/prose.md", "multi", "CP-2", "5".repeat(64)),
      out("m/other.md", "multi", "CP-3", "6".repeat(64), { events: [wall(20)], run: "elsewhere" }),
      out("m/liq.md", "multi", "CP-2D", "7".repeat(64), { events: [wall(20)] }),
      out("m/cost.md", "multi", "CP-4", "8".repeat(64), {
        events: [{ table: 20, lane: "Cost", gap: null }],
      }),
    ],
    {
      [J]: [section("Findings", 2, 1), bottom(), section("Events: Wall", 3, 19, events(20, LEAK))],
      ["5".repeat(64)]: [section("Findings", 2, 1, text(2, "P".repeat(900)))],
      ["6".repeat(64)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, LEAK)),
      ],
      ["7".repeat(64)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
      ["8".repeat(64)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Cost", 3, 19, events(20, EARLIER)),
      ],
    },
  );
  // 9. A row that cannot be placed -> "unknown".
  add(
    "unp",
    "unp-run",
    { "CP-2D": mod(["u/liq.md"]) },
    [out("u/liq.md", "unp", "CP-2D", "9".repeat(64), { events: [wall(20)] })],
    {
      ["9".repeat(64)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, UNPLACED, NORTHBRIDGE)),
      ],
    },
  );
  // 10. No readable as-of -> "unknown".
  add(
    "noasof",
    "noasof-run",
    { "CP-2D": mod(["z/liq.md"]) },
    [out("z/liq.md", "noasof", "CP-2D", "0".repeat(64), { events: [wall(20)] })],
    {
      ["0".repeat(64)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
    { asOf: null },
  );
  // 11. No level-3 section with blocks at all: events at level 2.
  add(
    "nodecider",
    "nodecider-run",
    { "CP-2D": mod(["k/liq.md"]) },
    [out("k/liq.md", "nodecider", "CP-2D", "ab".repeat(32), { events: [wall(20)] })],
    {
      ["ab".repeat(32)]: [
        section("Findings", 2, 1, text(2, "p")),
        section("Events: Wall", 2, 19, events(20, NORTHBRIDGE)),
        section("Sources", 2, 40, text(41, "s")),
      ],
    },
  );
  // 12. A stated gap with an assessable output; a shared handoff between two modules, each its own table.
  add(
    "shared",
    "shared-run",
    { "CP-2D": mod(["s/a.md"]), "CP-4": mod(["s/b.md"]) },
    [
      out("s/a.md", "shared", "CP-2D", "cd".repeat(32), { events: [wall(20)] }),
      out("s/b.md", "shared", "CP-4", "cd".repeat(32), {
        events: [{ table: 30, lane: "Cost", gap: "Stated gap." }],
      }),
    ],
    {
      ["cd".repeat(32)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
        section("Events: Cost", 3, 29, events(30, HISTORICAL)),
      ],
    },
  );
  // 13. A credit screening CP-L10 handoff, whose findings the reader marks as registers.
  add(
    "screen",
    "screen-run",
    { "CP-L10": mod(["c/l10.md"]) },
    [out("c/l10.md", "screen", "CP-L10", "ef".repeat(32), { events: [wall(20)] })],
    {
      ["ef".repeat(32)]: [
        section("Findings", 2, 1),
        section("Credit screen", 3, 2, text(3, "s")),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
    { pathway: "credit_screening" },
  );
  // 14. A selected output whose handoff the publication lacks, and a module whose default is unlisted.
  add(
    "nohand",
    "nohand-run",
    { "CP-2D": mod(["x/liq.md"]), "CP-4": mod([], "x/ghost.md") },
    [
      out("x/liq.md", "nohand", "CP-2D", "12".repeat(32), { events: [wall(20)] }),
      out("x/ghost.md", "nohand", "CP-4", "34".repeat(32), { events: [wall(20)] }),
    ],
    {
      ["34".repeat(32)]: [
        section("Findings", 2, 1),
        bottom(),
        section("Events: Wall", 3, 19, events(20, NORTHBRIDGE)),
      ],
    },
  );

  return {
    catalogue: { real: [] },
    workspace: { runs, outputs, handoffs, models: [] },
    chips: {},
  } as unknown as Snapshot;
}

function workspaceOf(snapshot: Snapshot): Workspace {
  return snapshot.workspace as unknown as Workspace;
}

// ---- The frozen selection rule, written from the spec (not production code). ----

function reduce(snapshot: Snapshot, key: string): Payload {
  const ws = workspaceOf(snapshot);
  const run = ws.runs[key];
  if (!run) throw new Error(`no run ${key}`);
  const modules: Payload["modules"] = {};
  const outputs: Payload["outputs"] = {};
  for (const [moduleId, module] of Object.entries(run.modules)) {
    const id = module.default;
    const o = id === null ? undefined : ws.outputs[id];
    if (!id || !o || !module.outputs.includes(id) || o.module !== moduleId) continue;
    if (o.run && o.run !== key) continue;
    if (o.parseError || !o.events || o.events.length === 0) continue;
    modules[moduleId] = { outputs: [id], default: id };
    outputs[id] = {
      id: o.id,
      module: o.module,
      sha256: o.sha256,
      ...(o.state && "established" in o.state
        ? { state: { established: o.state.established } }
        : {}),
      events: o.events.map(({ table, lane, gap }) => ({ table, lane, gap })),
    };
  }
  const handoffs: Payload["handoffs"] = {};
  for (const sha of new Set(Object.values(outputs).map((o) => o.sha256))) {
    const wanted = new Set<number>();
    for (const o of Object.values(outputs))
      if (o.sha256 === sha)
        for (const d of o.events) if (Number.isInteger(d.table) && d.table > 0) wanted.add(d.table);
    const sections = ws.handoffs[sha] ?? [];
    const decider = sections.findIndex((s) => s.level === 3 && s.blocks.length > 0);
    const kept: SectionT[] = [];
    sections.forEach((s, i) => {
      const mine = s.blocks.filter((b) => b.type === "table" && wanted.has(b.line));
      const context = decider >= 0 && i <= decider;
      if (!context && mine.length === 0) return;
      kept.push({
        heading: s.heading,
        level: s.level,
        line: s.line,
        blocks: i === decider ? s.blocks : mine,
      });
    });
    if (kept.length > 0) handoffs[sha] = kept;
  }
  return { folder: run.folder, asOf: run.asOf, pathway: run.pathway, modules, outputs, handoffs };
}

/** The Snapshot the reader needs from a payload, rebuilt here (the test's own, not production's). */
function rebuild(key: string, payload: Payload): Snapshot {
  return {
    catalogue: { real: [] },
    workspace: {
      runs: {
        [key]: {
          folder: payload.folder,
          asOf: payload.asOf,
          pathway: payload.pathway,
          modules: payload.modules,
        },
      },
      outputs: payload.outputs,
      handoffs: payload.handoffs,
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

const size = (value: unknown) => JSON.stringify(value).length;
const full = fullSnapshot();
const keys = Object.keys(full.workspace.runs);
const folders = new Map(Object.entries(full.workspace.runs).map(([key, run]) => [key, run.folder]));
const folderOf = (key: string) => folders.get(key) ?? "";
const direct = (key: string) => rebuild(key, reduce(full, key));
const production = (key: string): Snapshot =>
  calendarSnapshot(key, reduce(full, key) satisfies CalendarPayload);

describe("the reduced snapshot gives the Library the same next event as the full one", () => {
  it.each(keys)("run %s, rebuilt by the test", (key) => {
    expect(nextDatedEvent(direct(key), folderOf(key))).toEqual(nextDatedEvent(full, folderOf(key)));
  });

  it.each(keys)("run %s, rebuilt by calendarSnapshot", (key) => {
    expect(nextDatedEvent(production(key), folderOf(key))).toEqual(
      nextDatedEvent(full, folderOf(key)),
    );
  });

  it("covers every shape of result the Library sorts on", () => {
    const results = keys.map((key) => nextDatedEvent(full, folderOf(key)));
    expect(results.some((r) => typeof r === "object")).toBe(true);
    expect(results).toContain("none");
    expect(results).toContain("unknown");
  });
});

describe("the expected values are fixed independently of the reduction", () => {
  const href = (id: string, sha: string, line: number) =>
    `/report/${folderOf("nb")}#evidence/${encodeURIComponent(id)}~${sha}-${String(line)}`;

  it("Northbridge: the upcoming Scheduled event, exactly as written", () => {
    const expected = {
      date: "2025-03-31",
      name: "Synthetic note",
      from: Date.UTC(2025, 2, 31),
      status: "Scheduled — matures",
      withinRecordedPeriod: false,
      unplaced: false,
      href: href("nb/liq.md", A, 22),
    };
    expect(nextDatedEvent(full, "northbridge")).toEqual(expected);
    expect(nextDatedEvent(direct("nb"), "northbridge")).toEqual(expected);
  });

  it("a Historical-only table is none, a blocked output shows no rows, a stated gap is unknown", () => {
    for (const [key, folder, expected] of [
      ["hist", "hist-run", "none"],
      ["na", "na-run", "none"],
      ["nagap", "nagap-run", "unknown"],
      ["est", "est-run", "none"],
      ["dup", "dup-run", "unknown"],
      ["nondef", "nondef-run", "none"],
      ["noasof", "noasof-run", "unknown"],
    ] as const) {
      expect(nextDatedEvent(full, folder)).toBe(expected);
      expect(nextDatedEvent(direct(key), folder)).toBe(expected);
    }
  });

  it("an event that cannot be placed is reported beside the placed one, unplaced true", () => {
    for (const snapshot of [full, direct("unp")])
      expect(nextDatedEvent(snapshot, "unp-run")).toMatchObject({
        date: "2025-03-31",
        unplaced: true,
      });
  });

  it("the earliest upcoming event across modules wins; an unreadable or other-run output adds none", () => {
    // The parse-error and other-run outputs hold an earlier row (2025-01-20): a leak would win.
    for (const snapshot of [full, direct("multi")])
      expect(nextDatedEvent(snapshot, "multi-run")).toMatchObject({
        date: "2025-02-10",
        name: "Revolver review",
      });
  });
});

describe("the reduction is a real reduction and drops what the reader never reads", () => {
  it("is much smaller than the full snapshot", () => {
    expect(size(direct("nb"))).toBeLessThan(size(full) / 4);
    const reduced = JSON.stringify(reduce(full, "nb"));
    expect(reduced).not.toContain("X".repeat(50));
    expect(reduced).not.toContain("summary");
    expect(reduced).not.toContain("Chart data");
  });

  it("keeps no non-default or event-less output and no handoff of one", () => {
    const nondef = reduce(full, "nondef");
    expect(Object.keys(nondef.outputs)).toEqual(["o/new.md"]);
    expect(Object.keys(nondef.handoffs)).toEqual([I]);
    const multi = reduce(full, "multi");
    expect(Object.keys(multi.outputs).sort()).toEqual(["m/cost.md", "m/liq.md"]);
  });
});

describe("calendarSnapshot (T5a-2) rebuilds a snapshot that reads the fixed values", () => {
  const folder = (key: string) => folderOf(key);

  it("Northbridge: the upcoming Scheduled event", () => {
    expect(nextDatedEvent(production("nb"), folder("nb"))).toEqual(
      nextDatedEvent(full, "northbridge"),
    );
    expect(nextDatedEvent(production("nb"), folder("nb"))).toMatchObject({
      date: "2025-03-31",
      name: "Synthetic note",
      status: "Scheduled — matures",
    });
  });

  it("none, none, unknown, unknown for the Historical, blocked, blocked-with-gap and no-as-of runs", () => {
    for (const [key, expected] of [
      ["hist", "none"],
      ["na", "none"],
      ["nagap", "unknown"],
      ["noasof", "unknown"],
    ] as const)
      expect(nextDatedEvent(production(key), folder(key))).toBe(expected);
  });

  it("the earliest event across modules, and an unplaced row beside a placed one", () => {
    expect(nextDatedEvent(production("multi"), folder("multi"))).toMatchObject({
      date: "2025-02-10",
      name: "Revolver review",
    });
    expect(nextDatedEvent(production("unp"), folder("unp"))).toMatchObject({
      date: "2025-03-31",
      unplaced: true,
    });
  });
});
