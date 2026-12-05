import { expect, it } from "vitest";
import type { CatalogueRun, LibraryIndex } from "../publishedReport";
import { groupIssuers, matchesQuery, RUN_STATES, sectorSlots } from "./group";

const run = (id: string, date: string): CatalogueRun => ({
  id,
  name: "Gamma GmbH",
  issuer: "Gamma GmbH",
  title: "Full credit assessment",
  date,
  sector: "",
  period: "FY2025",
  metrics: {},
});

it("groups an unpublished newest run alone, with no report to open, apart from the issuer's published runs", () => {
  const index: LibraryIndex = {
    catalogue: { real: [run("g-2026", "2026-03-31"), run("g-2025", "2025-03-31")] },
    workspace: { runs: { g25: { folder: "g-2025", issuerKey: "gamma", pathway: null } } },
  };
  const groups = groupIssuers(index);
  expect(groups.map((group) => [group.newest.id, group.state, group.linked?.id])).toEqual([
    ["g-2026", "No report published", undefined],
    ["g-2025", "Unverified", "g-2025"],
  ]);
});

it("always opens the report of the run it draws: a row's linked run is its newest or none", () => {
  const index: LibraryIndex = {
    catalogue: {
      real: [run("g-2026", "2026-03-31"), run("g-2025", "2025-03-31"), run("g-2024", "2024-03-31")],
    },
    workspace: {
      runs: {
        a: { folder: "g-2026", issuerKey: "gamma", pathway: null },
        b: { folder: "g-2025", issuerKey: "gamma", pathway: null },
      },
    },
  };
  for (const group of groupIssuers(index))
    expect(group.linked === undefined || group.linked === group.newest).toBe(true);
});

it("gives the first five sectors slots 3, 4, 5, 6, 8 in order of first appearance, then slot 8", () => {
  const sectored = (id: string, issuer: string, sector: string): CatalogueRun => ({
    ...run(id, "2026-03-31"),
    name: issuer,
    issuer,
    sector,
  });
  const index: LibraryIndex = {
    catalogue: {
      real: [
        sectored("a", "A", "Telecom"),
        sectored("b", "B", ""),
        sectored("c", "C", "Retail"),
        sectored("d", "D", "Telecom"),
        sectored("e", "E", "Energy"),
        sectored("f", "F", "Media"),
        sectored("g", "G", "Autos"),
        sectored("h", "H", "Chemicals"),
        sectored("i", "I", "Software"),
      ],
    },
    workspace: { runs: {} },
  };
  expect([...sectorSlots(index)]).toEqual([
    ["Telecom", 3],
    ["Retail", 4],
    ["Energy", 5],
    ["Media", 6],
    ["Autos", 8],
    ["Chemicals", 8],
    ["Software", 8],
  ]);
});

it("keeps catalogue sector order across interleaved runs and excludes ambiguous folders", () => {
  const entry = (id: string, sector: string) => ({ ...run(id, "2026-03-31"), sector });
  const index: LibraryIndex = {
    catalogue: {
      real: [
        entry("a1", "Telecom"),
        entry("dup", "Unlisted"),
        entry("b", "Retail"),
        entry("a2", "Media"),
        entry("dup", "Unlisted"),
      ],
    },
    workspace: {
      runs: {
        a1: { folder: "a1", issuerKey: "a", pathway: null },
        a2: { folder: "a2", issuerKey: "a", pathway: null },
      },
    },
  };
  expect([...sectorSlots(index)]).toEqual([
    ["Telecom", 3],
    ["Retail", 4],
    ["Media", 5],
  ]);
});

it("UX-1 matches ISO, displayed long-month, and short-month dates in search queries", () => {
  const index: LibraryIndex = {
    catalogue: {
      real: [
        { ...run("b-1", "2026-03-31"), name: "Birch Logistics", issuer: "Birch Logistics" },
        { ...run("a-1", "2025-12-31"), name: "Atlas Components", issuer: "Atlas Components" },
      ],
    },
    workspace: {
      runs: {
        b: { folder: "b-1", issuerKey: "birch", pathway: "lite_credit_assessment" },
        a: { folder: "a-1", issuerKey: "atlas", pathway: "deep_credit_assessment" },
      },
    },
  };
  const [birch, atlas] = groupIssuers(index);
  if (!birch || !atlas) throw new Error("missing groups");
  for (const q of ["2026-03-31", "31 March 2026", "31 Mar 2026"]) {
    expect(matchesQuery(birch, q), q).toBe(true);
    expect(matchesQuery(atlas, q), q).toBe(false);
  }
  for (const q of ["31 December 2025", "Dec 2025"]) {
    expect(matchesQuery(atlas, q), q).toBe(true);
    expect(matchesQuery(birch, q), q).toBe(false);
  }
  for (const q of ["Atlas 2025", "Atlas Deep"]) {
    expect(matchesQuery(atlas, q), q).toBe(true);
    expect(matchesQuery(birch, q), q).toBe(false);
  }
});

it("orders same-day entries by normalized UTC publishedAt rather than raw string comparison", () => {
  const index: LibraryIndex = {
    catalogue: {
      real: [run("a-whole", "2026-03-31"), run("a-half", "2026-03-31")],
    },
    workspace: {
      runs: {
        whole: {
          folder: "a-whole",
          issuerKey: "gamma",
          pathway: "lite_credit_assessment",
          publishedAt: "2026-03-31T10:00:00Z",
        },
        half: {
          folder: "a-half",
          issuerKey: "gamma",
          pathway: "lite_credit_assessment",
          publishedAt: "2026-03-31T10:00:00.500Z",
        },
      },
    },
  };
  const [group] = groupIssuers(index);
  expect(group?.entries.map((e) => e.id)).toEqual(["a-half", "a-whole"]);
});

it("promotes Partial to a first-class RunState in RUN_STATES and isolates partial runs by state", () => {
  expect(RUN_STATES).toContain("Partial");
  const groups = groupIssuers({
    catalogue: {
      real: [
        { ...run("std-1", "2026-03-31"), name: "Std Co", issuer: "Std Co" },
        {
          ...run("part-1", "2026-03-31"),
          name: "Part Co",
          issuer: "Part Co",
          title: "Earnings Update",
        },
      ],
    },
    workspace: {
      runs: {
        std: {
          folder: "std-1",
          issuerKey: "std",
          pathway: "credit_snapshot",
          publicationVerified: true,
          assessmentScope: "standard",
          lead: {
            module: "CP-2",
            output: "std-1/CP-2.md",
            sha256: "a".repeat(64),
            line: 1,
            text: "Stable.",
          },
        },
        part: {
          folder: "part-1",
          issuerKey: "part",
          pathway: "earnings_update",
          publicationVerified: true,
          assessmentScope: "partial",
        },
      },
    },
  });
  expect(groups.map((g) => [g.newest.id, g.state])).toEqual([
    ["std-1", "Delivered"],
    ["part-1", "Partial"],
  ]);
  expect(groups.filter((g) => g.state === "Delivered").map((g) => g.newest.id)).toEqual(["std-1"]);
  expect(groups.filter((g) => g.state === "Partial").map((g) => g.newest.id)).toEqual(["part-1"]);
});

it("marks a verified relative_value run with assessmentScope standard as Partial both unfiltered and filtered", () => {
  const index: LibraryIndex = {
    catalogue: {
      real: [
        {
          ...run("rv-1", "2026-03-31"),
          name: "Rel Co",
          issuer: "Rel Co",
          title: "Relative Value",
        },
      ],
    },
    workspace: {
      runs: {
        rv: {
          folder: "rv-1",
          issuerKey: "rel",
          pathway: "relative_value",
          publicationVerified: true,
          assessmentScope: "standard",
        },
      },
    },
  };
  const [unfiltered] = groupIssuers(index, "all");
  const [filtered] = groupIssuers(index, "Relative Value");
  expect(unfiltered?.state).toBe("Partial");
  expect(unfiltered?.partial).toBe(true);
  expect(unfiltered?.assessmentUnavailable).toBe(true);
  expect(filtered?.state).toBe("Partial");
  expect(filtered?.partial).toBe(true);
  expect(filtered?.assessmentUnavailable).toBe(false);
});

it("marks a run whose publication is not verified, or whose scope is unverified, Unverified, never Delivered (E-LB-04, D146)", () => {
  const base = { issuerKey: "g", pathway: "credit_snapshot" };
  const groupFor = (runFields: object) =>
    groupIssuers({
      catalogue: { real: [run("g-1", "2026-03-31")] },
      workspace: { runs: { g: { folder: "g-1", ...base, ...runFields } } },
    })[0];
  expect(groupFor({ publicationVerified: false })?.state).toBe("Unverified");
  expect(groupFor({ publicationVerified: true, assessmentScope: "unverified" })?.state).toBe(
    "Unverified",
  );
  expect(RUN_STATES).toContain("Unverified");
});
