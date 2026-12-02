import { describe, expect, it } from "vitest";
import { libraryDesk, libraryTableRows, type LibraryReply } from "./adapter";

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
});
