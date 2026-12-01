import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
import type { CatalogueRun, LibraryIndex, LibraryRun } from "../publishedReport";
import { groupIssuers } from "./group";

const entry = (id: string, date: string): CatalogueRun => ({
  id,
  name: "Delta Corp",
  issuer: "Delta Corp",
  title: "Full credit assessment",
  date,
  sector: "Food",
  period: "FY2026",
  metrics: {},
});
const lead = {
  module: "CP-2",
  output: "d/CP-2.md",
  sha256: "a".repeat(64),
  line: 1,
  text: "Stable.",
};
const record = (folder: string, verified: boolean): LibraryRun => ({
  folder,
  issuerKey: "id:delta",
  pathway: "lite_credit_assessment",
  publicationVerified: verified,
  assessmentScope: verified ? "standard" : "unverified",
  publishedAt: verified ? "2026-01-05T09:00:00+00:00" : null,
  ...(verified ? { lead } : {}),
});

it("R18-5: a newer run the service has not published nests under its issuer with its own state", () => {
  const index: LibraryIndex = {
    catalogue: { real: [entry("d-2026", "2026-06-30"), entry("d-2025", "2025-12-31")] },
    workspace: { runs: { n: record("d-2026", false), o: record("d-2025", true) } },
  };
  const groups = groupIssuers(index);
  expect(groups).toHaveLength(1);
  const [group] = groups;
  expect(group?.entries.map((e) => e.id)).toEqual(["d-2026", "d-2025"]);
  expect([...(group?.runStates ?? [])]).toEqual([
    ["d-2026", "No report published"],
    ["d-2025", "Delivered"],
  ]);
  // The row draws, and Open leads to, the latest PUBLISHED report, not the newer unpublished run.
  expect(group?.standing.id).toBe("d-2025");
  expect(group?.linked?.id).toBe("d-2025");
  expect([...(group?.openable ?? [])]).toEqual(["d-2025"]);
  expect(group?.state).toBe("Delivered");
});

it("R18-5: an issuer whose only run is unpublished is one row saying so, with nothing to open", () => {
  const index: LibraryIndex = {
    catalogue: { real: [entry("d-2026", "2026-06-30")] },
    workspace: { runs: { n: record("d-2026", false) } },
  };
  const [group] = groupIssuers(index);
  expect(group?.state).toBe("No report published");
  expect(group?.linked).toBeUndefined();
  expect(group?.published).toBeUndefined();
});

// R18-6: Halden's four authored runs, read from the read-only fixture the Changes tests use.
type FixtureRun = { id: string; head: { issuerName: string; pathway: string }; overview: unknown };
const fixture = JSON.parse(
  readFileSync(
    path.resolve(import.meta.dirname, "..", "..", "..", "..", "fixtures", "library.json"),
    "utf8",
  ),
) as { slice: { issuers: { id: string; runs: FixtureRun[] }[] } };

it("R18-6: Halden's authored runs make one row; the run without a report is nested, not published", () => {
  const halden = fixture.slice.issuers.find((issuer) => issuer.id === "halden-aerostructures");
  if (!halden) throw new Error("no Halden in the fixture");
  // The fixture authors a report (an overview) for 2026-09-30, 2026-03-31 and 2025-09-30; the run
  // of 2026-06-30 has none (history: report null).
  const index: LibraryIndex = {
    catalogue: { real: halden.runs.map((run) => entry(run.id, run.id)) },
    workspace: {
      runs: Object.fromEntries(
        halden.runs.map((run) => [run.id, record(run.id, run.overview !== null)]),
      ),
    },
  };
  const groups = groupIssuers(index);
  expect(groups).toHaveLength(1);
  const [group] = groups;
  expect(group?.entries.map((e) => e.id)).toEqual([
    "2026-09-30",
    "2026-06-30",
    "2026-03-31",
    "2025-09-30",
  ]);
  expect([...(group?.runStates ?? [])].map(([id, state]) => `${id} ${state}`)).toEqual([
    "2026-09-30 Delivered",
    "2026-06-30 No report published",
    "2026-03-31 Delivered",
    "2025-09-30 Delivered",
  ]);
  expect([...(group?.openable ?? [])].sort()).toEqual(["2025-09-30", "2026-03-31", "2026-09-30"]);
  expect(group?.standing.id).toBe("2026-09-30");
});
