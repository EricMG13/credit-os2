import { expect, it } from "vitest";
import type { CatalogueRun, LibraryRun } from "../publishedReport";
import { groupIssuers } from "./group";
import type { NextEventState } from "./nextEvent";
import { coverageHref, newsCount, sectionsOf, sortGroups, type ShelfIndex } from "./shelf";

// Hand-authored from the R18 answer key: two separate saved cases (TransDigm Deep as of
// 2024-09-30, Northbridge Credit Snapshot as of 2025-03-31) plus a deliberate multi-run mock.
const entry = (
  id: string,
  name: string,
  date: string,
  title: string,
  sector: string,
): CatalogueRun => ({
  id,
  name,
  issuer: name,
  title,
  date,
  sector,
  period: `FY${date.slice(0, 4)}`,
  metrics: {},
});

const published = (folder: string, issuerKey: string, pathway: string, at: string): LibraryRun => ({
  folder,
  issuerKey,
  pathway,
  publicationVerified: true,
  assessmentScope: "standard",
  publishedAt: at,
  lead: {
    module: "CP-2",
    output: `${folder}/CP-2.md`,
    sha256: "a".repeat(64),
    line: 1,
    text: "Stable.",
  },
});

const TD = "transdigm-group-incorporated";
const NB = "northbridge-synthetic-group";
const HA = "halden-aerostructures";

const index = (news?: ShelfIndex["news"]): ShelfIndex => ({
  catalogue: {
    real: [
      entry(
        "20261125-162721-01",
        "TransDigm Group Incorporated",
        "2024-09-30",
        "Deep credit assessment",
        "Aerospace",
      ),
      entry(
        "20261130-205230-01",
        "Northbridge Synthetic Group",
        "2025-03-31",
        "Credit Snapshot",
        "Industrials",
      ),
      entry(
        "halden-2025",
        "Halden Aerostructures",
        "2025-12-31",
        "Full credit assessment",
        "Aerospace",
      ),
    ],
  },
  workspace: {
    runs: {
      a: published("20261125-162721-01", TD, "deep_credit_assessment", "2026-11-25T16:27:21+00:00"),
      b: published("20261130-205230-01", NB, "credit_snapshot", "2026-11-30T20:52:30+00:00"),
      // Halden's newer run is not published; only the older one is.
      c: published("halden-2025", HA, "lite_credit_assessment", "2026-01-05T09:00:00+00:00"),
    },
  },
  news,
});

const groups = (news?: ShelfIndex["news"]) => groupIssuers(index(news));
const named = (list: ReturnType<typeof groups>) => list.map((group) => group.standing.name);
// The Calendar's interval for the written date, as hand-written UTC milliseconds.
const day = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d);
const found = (date: string, name: string, from: number, to = from): NextEventState => ({
  status: "found",
  event: {
    date,
    from,
    to,
    name,
    status: "",
    withinRecordedPeriod: false,
    href: "",
    unplaced: false,
  },
});

it("links each row to Coverage with its issuer key selected", () => {
  const byName = new Map(groups().map((group) => [group.standing.name, group]));
  const of = (name: string) => {
    const group = byName.get(name);
    if (!group) throw new Error(`no row for ${name}`);
    return group;
  };
  expect(coverageHref(of("TransDigm Group Incorporated"))).toBe(
    "/coverage?issuer=transdigm-group-incorporated",
  );
  expect(coverageHref(of("Northbridge Synthetic Group"))).toBe(
    "/coverage?issuer=northbridge-synthetic-group",
  );
});

it("a known authorized count is that exact count, a linked issuer with no stories is 0, and an unlinked issuer has none", () => {
  const list = groups({
    [TD]: { count7d: 3, flag: null, latest: null },
    [NB]: { count7d: 0, flag: null, latest: null },
  });
  const count = Object.fromEntries(
    list.map((group) => [
      group.standing.name,
      newsCount(
        group,
        index({
          [TD]: { count7d: 3, flag: null, latest: null },
          [NB]: { count7d: 0, flag: null, latest: null },
        }).news,
      ),
    ]),
  );
  expect(count["TransDigm Group Incorporated"]).toBe(3);
  expect(count["Northbridge Synthetic Group"]).toBe(0);
  expect(count["Halden Aerostructures"]).toBeUndefined();
});

it("draws no count when news is absent altogether, and never counts another issuer's entry", () => {
  const list = groups();
  expect(list.map((group) => newsCount(group, undefined))).toEqual([
    undefined,
    undefined,
    undefined,
  ]);
  const other = { "someone-else": { count7d: 9, flag: null, latest: null } };
  expect(list.map((group) => newsCount(group, other))).toEqual([undefined, undefined, undefined]);
});

it("sorts by issuer name", () => {
  expect(named(sortGroups(groups(), "issuer", () => undefined))).toEqual([
    "Halden Aerostructures",
    "Northbridge Synthetic Group",
    "TransDigm Group Incorporated",
  ]);
});

it("sorts by last updated, newest publication first, an issuer with none published last", () => {
  expect(named(sortGroups(groups(), "updated", () => undefined))).toEqual([
    "Northbridge Synthetic Group", // 2026-11-30
    "TransDigm Group Incorporated", // 2026-11-25
    "Halden Aerostructures", // 2026-01-05
  ]);
});

it("sorts by next event date; equal dates by label then issuer; unavailable and unreadable dates last", () => {
  const next = (group: { standing: { name: string } }): NextEventState | undefined =>
    ({
      "TransDigm Group Incorporated": found("2026-12-15", "Maturity", day(2026, 12, 15)),
      "Northbridge Synthetic Group": found("2026-12-15", "Coupon", day(2026, 12, 15)),
      "Halden Aerostructures": { status: "none" },
    })[group.standing.name] as NextEventState;
  expect(named(sortGroups(groups(), "next", next))).toEqual([
    "Northbridge Synthetic Group", // 15 Dec, Coupon < Maturity
    "TransDigm Group Incorporated",
    "Halden Aerostructures", // no upcoming date: last, never an invented date
  ]);
  const earlier = (group: { standing: { name: string } }): NextEventState | undefined =>
    group.standing.name === "Halden Aerostructures"
      ? found("2026-12-01", "Call", day(2026, 12, 1))
      : found("2027-01-10", "Maturity", day(2027, 1, 10));
  expect(named(sortGroups(groups(), "next", earlier))[0]).toBe("Halden Aerostructures");
  const written = (group: { standing: { name: string } }): NextEventState | undefined =>
    group.standing.name === "Halden Aerostructures"
      ? found("2027", "Year only", day(2027, 1, 1), day(2027, 12, 31))
      : found("2027-01-10", "Maturity", day(2027, 1, 10));
  // 2027 spans 1 Jan to 31 Dec 2027: it starts before 10 Jan 2027, so it sorts first.
  expect(named(sortGroups(groups(), "next", written))[0]).toBe("Halden Aerostructures");
  // The same from: the shorter span first.
  const tie = (group: { standing: { name: string } }): NextEventState | undefined =>
    group.standing.name === "Halden Aerostructures"
      ? found("2027-Q1", "Quarter", day(2027, 1, 1), day(2027, 3, 31))
      : group.standing.name === "Northbridge Synthetic Group"
        ? found("2027-01-01", "Day", day(2027, 1, 1))
        : found("2027", "Year", day(2027, 1, 1), day(2027, 12, 31));
  expect(named(sortGroups(groups(), "next", tie))).toEqual([
    "Northbridge Synthetic Group",
    "Halden Aerostructures",
    "TransDigm Group Incorporated",
  ]);
});

it("groups by sector and by pathway with interleaved issuers, keeping the chosen sort inside each", () => {
  const sorted = sortGroups(groups(), "issuer", () => undefined);
  expect(
    sectionsOf(sorted, "sector").map(({ heading, groups: rows }) => [heading, named(rows)]),
  ).toEqual([
    ["Aerospace", ["Halden Aerostructures", "TransDigm Group Incorporated"]],
    ["Industrials", ["Northbridge Synthetic Group"]],
  ]);
  expect(
    sectionsOf(sorted, "pathway").map(({ heading, groups: rows }) => [heading, named(rows)]),
  ).toEqual([
    ["Deep credit assessment", ["TransDigm Group Incorporated"]],
    ["Full credit assessment", ["Northbridge Synthetic Group"]],
    ["Lite credit assessment", ["Halden Aerostructures"]],
  ]);
  expect(sectionsOf(sorted, "none")).toEqual([{ heading: "", groups: sorted }]);
});

it("gives every run its own state: published runs delivered, a run with no published record not published", () => {
  const unpublishedNewer: ShelfIndex = {
    catalogue: {
      real: [
        entry("h-2026", "Halden Aerostructures", "2026-03-31", "Credit Snapshot", "Aerospace"),
        entry(
          "h-2025",
          "Halden Aerostructures",
          "2025-12-31",
          "Full credit assessment",
          "Aerospace",
        ),
      ],
    },
    workspace: {
      runs: { c: published("h-2025", HA, "lite_credit_assessment", "2026-01-05T09:00:00+00:00") },
    },
  };
  const states = groupIssuers(unpublishedNewer).flatMap((group) => [...group.runStates]);
  expect(states).toEqual([
    ["h-2026", "No report published"],
    ["h-2025", "Delivered"],
  ]);
  const preview = groupIssuers({ ...unpublishedNewer, preview: { reason: "Test preview." } });
  expect(preview.flatMap((group) => [...group.runStates])[1]).toEqual(["h-2025", "Test preview"]);
});

it("puts the not-recorded group last when grouped by sector or by pathway", () => {
  const list = groups();
  const blank = list.map((group) => ({
    ...group,
    pathway: "",
    standing: {
      ...group.standing,
      title: "",
      sector: group.standing.name.startsWith("H") ? "" : "Zebra",
    },
  }));
  expect(sectionsOf(blank, "sector").map(({ heading }) => heading)).toEqual([
    "Zebra",
    "Sector not recorded",
  ]);
  expect(sectionsOf(blank, "pathway").map(({ heading }) => heading)).toEqual([
    "Pathway not recorded",
  ]);
  const mixed = list.map((group, i) => ({
    ...group,
    pathway: i === 0 ? "" : group.pathway,
    standing: { ...group.standing, title: i === 0 ? "" : group.standing.title },
  }));
  expect(sectionsOf(mixed, "pathway").at(-1)?.heading).toBe("Pathway not recorded");
});
