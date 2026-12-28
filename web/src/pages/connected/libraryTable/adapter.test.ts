import { describe, expect, it } from "vitest";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { nextDatedEvent } from "../libraryRows/nextEvent";
import { libraryDesk, libraryTableRows, type LibraryReply } from "./adapter";
import { calendarSnapshot, type CalendarPayload } from "./calendarPayload";

const SHA = "c".repeat(64);

/** A one-event Calendar payload for `folder`, holding a single upcoming event row. */
function calendarFor(folder: string): CalendarPayload {
  const cells = ["2025-03-31", "day", "2024-11-07", "Synthetic note", "Scheduled", "p.1", "Wall"];
  const id = `${folder}/liq.md`;
  return {
    folder,
    asOf: "2025-01-31",
    pathway: "credit_snapshot",
    modules: { "CP-2D": { outputs: [id], default: id } },
    outputs: {
      [id]: {
        id,
        module: "CP-2D",
        sha256: SHA,
        state: { established: true },
        events: [{ table: 20, lane: "Wall", gap: null }],
      },
    },
    handoffs: {
      [SHA]: [
        {
          heading: "Events: Wall",
          level: 3,
          line: 19,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: EVENT_HEADERS,
              rows: [{ line: 22, cells }],
            },
          ],
        },
      ],
    },
  };
}

const metric = (value: string | null, unit: string | null, period: string | null) => ({
  value,
  unit,
  period,
});

function reply(over: Partial<LibraryReply> = {}, metrics = {}): LibraryReply {
  return {
    catalogue: {
      real: [
        {
          id: "a-run",
          name: "A",
          issuer: "A Co",
          title: "Full credit assessment",
          date: "2025-01-31",
          sector: "",
          period: "FY24",
          metrics,
        },
      ],
    },
    workspace: {
      runs: {
        a: {
          folder: "a-run",
          issuerKey: "a",
          pathway: "credit_snapshot",
          publicationVerified: true,
          assessmentScope: "standard",
          publishedAt: "2025-01-31T00:00:00Z",
        },
      },
    },
    ...over,
  };
}

describe("adapter extras", () => {
  it("draws a secured leverage figure as written, and unreadable calendars as unknown", () => {
    const index = reply();
    const run = index.workspace.runs.a;
    if (run)
      run.securedLeverage = { key: "secured_leverage", period: "FY24", unit: "x", value: "1.5" };
    const [row] = libraryTableRows(index);
    expect(row?.securedLev).toEqual({
      key: "secured_leverage",
      value: "1.5",
      unit: "x",
      period: "FY24",
    });
    expect(row?.gaps).toBeUndefined();
    expect(row?.nextEvent).toBeNull();
    expect(row?.nextEventState).toBe("unknown");
  });

  it("a metric lacking its value, unit or period is no figure, never zero", () => {
    const [row] = libraryTableRows(
      reply({}, { leverage: metric(null, "x", "FY24"), coverage: metric("3", null, "FY24") }),
    );
    expect(row?.totalLev).toBeNull();
    expect(row?.intCover).toBeNull();
  });

  it("an unknown desk state is absent", () => {
    expect(libraryDesk(reply({ rv: { desk: "weird", issuers: {} } }))).toBe("absent");
  });

  it("the next event link is the reader's own href, for a folder with a space", () => {
    const folder = "a run";
    const index = reply();
    const calendar = calendarFor(folder);
    const catalogueRun = index.catalogue.real[0];
    const run = index.workspace.runs.a;
    if (!catalogueRun || !run) throw new Error("fixture");
    catalogueRun.id = folder;
    run.folder = folder;
    run.calendar = calendar;
    const read = nextDatedEvent(calendarSnapshot("a", calendar), folder);
    if (typeof read === "string") throw new Error("fixture holds no event");
    expect(read.href).toContain("a%20run");
    expect(libraryTableRows(index)[0]?.nextEvent?.href).toBe(read.href);
  });

  it("a figure keeps the basis and label the catalogue wrote", () => {
    const coverage = {
      ...metric("4.00", "x", "FY24"),
      basis: "Reported EBITDA / cash interest on debt",
      label: "Cash interest cover",
    };
    const [row] = libraryTableRows(reply({}, { coverage }));
    expect(row?.intCover).toEqual({ key: "coverage", ...coverage });
  });

  it("the RV book's stated reasons are carried as gaps", () => {
    const rv = {
      desk: "configured",
      issuers: { a: { sectorL1: "X", sectorReason: "no BICS tab", ratingReason: "not rated" } },
    };
    expect(libraryTableRows(reply({ rv }))[0]?.gaps).toEqual([
      { field: "sectorL2", reason: "no BICS tab" },
      { field: "rating", reason: "not rated" },
    ]);
  });

  // S5 r2 L-S5c: rv keyed as Python's identity key (issuerKey || folder of the last record)
  it("a drawn run with no issuer key is looked up by its folder: Unclassified when absent", () => {
    const index = reply({ rv: { desk: "configured", issuers: {} } });
    const run = index.workspace.runs.a;
    if (run) delete run.issuerKey;
    const [row] = libraryTableRows(index);
    expect([row?.sectorL1, row?.sectorL2, row?.rating]).toEqual([
      "Unclassified",
      "Unclassified",
      null,
    ]);
  });
});
