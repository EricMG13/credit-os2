import { describe, expect, it } from "vitest";
import { libraryTableRows, type LibraryReply } from "./adapter";

/*
 * Answer key, S5 r2 L-S5c part b: a row's rv entry is looked up by the key Python builds
 * (`record.get("issuerKey") or record["folder"]` of the folder's LAST workspace record), the same
 * key as the row's `coverageKey`. Controller-owned; the implementer does not edit this file.
 */

type Run = LibraryReply["workspace"]["runs"][string];
type Rv = NonNullable<LibraryReply["rv"]>;

const FOLDER = "ridge-run";

function run(issuerKey?: string): Run {
  return {
    folder: FOLDER,
    ...(issuerKey === undefined ? {} : { issuerKey }),
    pathway: "credit_snapshot",
    publicationVerified: true,
    assessmentScope: "standard",
    publishedAt: "2025-01-31T00:00:00Z",
  };
}

function reply(runs: Record<string, Run>, rv: Rv): LibraryReply {
  return {
    catalogue: {
      real: [
        {
          id: FOLDER,
          name: "Ridge Co",
          issuer: "Ridge Co",
          title: "Full credit assessment",
          date: "2025-01-31",
          sector: "",
          period: "FY24",
          metrics: {},
        },
      ],
    },
    workspace: { runs },
    rv,
  };
}

const HELD = {
  sectorL1: "Communications",
  sectorL2: "Telecommunications",
  indexRating: "Ba3 / BB-",
};

function sectors(index: LibraryReply) {
  const [row] = libraryTableRows(index);
  return [row?.sectorL1, row?.sectorL2, row?.rating];
}

describe("the rv lookup uses Python's identity key", () => {
  it("a run with no issuerKey reads the entry keyed by its folder", () => {
    const index = reply({ r: run() }, { desk: "configured", issuers: { [FOLDER]: HELD } });
    expect(sectors(index)).toEqual(["Communications", "Telecommunications", "Ba3 / BB-"]);
  });

  it("an empty issuerKey falls back to the folder", () => {
    const index = reply({ r: run("") }, { desk: "configured", issuers: { [FOLDER]: HELD } });
    expect(sectors(index)).toEqual(["Communications", "Telecommunications", "Ba3 / BB-"]);
  });

  it("a folder with two records reads the entry of the last record's issuerKey", () => {
    const index = reply(
      { first: run("id:old"), last: run("id:new") },
      {
        desk: "configured",
        issuers: {
          "id:old": { sectorL1: "Old Sector", sectorL2: "Old Group", indexRating: "Caa1 / CCC+" },
          "id:new": HELD,
        },
      },
    );
    expect(sectors(index)).toEqual(["Communications", "Telecommunications", "Ba3 / BB-"]);
  });

  it("a configured desk with the issuer absent from rv reads Unclassified", () => {
    const index = reply(
      { r: run("id:ridge") },
      { desk: "configured", issuers: { "id:other": HELD } },
    );
    expect(sectors(index)).toEqual(["Unclassified", "Unclassified", null]);
  });

  it("a keyless run whose folder is absent from rv reads Unclassified, not Sector not known", () => {
    const index = reply({ r: run() }, { desk: "configured", issuers: { "id:other": HELD } });
    expect(sectors(index)).toEqual(["Unclassified", "Unclassified", null]);
  });
});
