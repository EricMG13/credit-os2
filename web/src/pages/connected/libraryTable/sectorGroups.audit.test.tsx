/**
 * Audit S1.1 (E-LB-01, E-LB-02, E-LB-03), answer key SPEC-targets.md `### LB-020` and
 * `### LB-022, LB-028`. Expected texts are literals written from the SPEC, not from the code.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

type Entry = { sectorL1: string; sectorL2?: string; sectorReason?: string };

function run(id: string, name: string, record: boolean) {
  return {
    catalogue: {
      id,
      name,
      issuer: name,
      title: "Full credit assessment",
      date: "2025-03-31",
      period: "FY24",
      metrics: {},
    },
    record: record
      ? {
          folder: id,
          issuerKey: id,
          pathway: "full_credit_assessment",
          publicationVerified: true,
          publishedAt: "2025-04-01T00:00:00Z",
        }
      : undefined,
  };
}

function reply(
  runs: ReturnType<typeof run>[],
  issuers: Record<string, Entry>,
  desk = "configured",
) {
  const records: Record<string, object> = {};
  for (const { catalogue, record } of runs) if (record) records[catalogue.id] = record;
  return {
    catalogue: { real: runs.map((r) => r.catalogue) },
    workspace: { runs: records },
    rv: { desk, issuers },
  };
}

beforeEach(() => {
  // jsdom has no layout: give the table's scroll box a height so rows are drawn.
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(800);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
  cleanup();
});

async function open(body: object) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(body))),
  );
  render(<ReportLibrary />);
  await screen.findAllByRole("button", { name: /Show runs of/ });
}

const rowOf = (issuer: string) => {
  const row = screen.getByRole("rowheader", { name: new RegExp(issuer) }).closest("tr");
  if (!row) throw new Error("issuer row not drawn");
  return row;
};

const mixed = () =>
  reply(
    [
      run("a", "Zed Tech", true),
      run("b", "Beta Energy", true),
      run("c", "Gone Co", true),
      run("d", "India NoPub", false),
    ],
    {
      a: { sectorL1: "Technology", sectorL2: "Software" },
      b: { sectorL1: "Energy", sectorL2: "Oil" },
    },
  );

describe("S1.1 E-LB-01: sector groups, unknown and unclassified last", () => {
  it("ascending: named sectors, then Sector not known, then Unclassified", async () => {
    await open(mixed());
    const groups = screen
      .getAllByRole("button", { name: /\(\d+\)$/ })
      .map((button) =>
        (button.getAttribute("aria-label") ?? button.textContent).replace(/ \(\d+\)$/, ""),
      );
    expect(groups).toEqual(["Energy", "Technology", "Sector not known", "Unclassified"]);
  });
});

describe("S1.1 E-LB-02: sector columns removed; group bar names L1 sector", () => {
  it("renders Charlie under its L1 group bar without Sector L1/L2 columns", async () => {
    await open(
      reply([run("c", "Charlie", true)], {
        c: { sectorL1: "Tech", sectorReason: "book gives no L2" },
      }),
    );
    expect(screen.getByRole("button", { name: "Tech (1)" })).toBeVisible();
    const row = rowOf("Charlie");
    expect(within(row).queryByRole("button", { name: /Sector L[12]: gap/ })).toBeNull();
  });

  it("L2 holds a value: no reason is attached to it", async () => {
    await open(
      reply([run("c", "Charlie", true)], {
        c: { sectorL1: "Tech", sectorL2: "Software", sectorReason: "book gives no L2" },
      }),
    );
    const row = rowOf("Charlie");
    expect(within(row).queryByRole("button", { name: /Sector L[12]: gap/ })).toBeNull();
  });
});

describe("S1.1 E-LB-03: no published run record", () => {
  it("groups under Sector not known, never Unclassified, with no Sector L1 note", async () => {
    await open(mixed());
    expect(screen.getByRole("button", { name: "Sector not known (1)" })).toBeVisible();
    expect(rowOf("India NoPub")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Sector L1: gap/ })).toBeNull();
  });

  it("no desk configured: no such note", async () => {
    await open(reply([run("d", "India NoPub", false)], {}, "not configured"));
    expect(screen.queryByRole("button", { name: /Sector L1: gap/ })).toBeNull();
  });
});
