// D-WCV-015 (T-WCV-028-E02). The unverified record has the shape `_report_metadata` writes
// (react_frontend/__init__.py:132-141) for a publication whose outputs did not all resolve.
// Issuer and run ids are synthetic.
import { expect, it } from "vitest";
import type { CatalogueRun, LibraryIndex, LibraryRun } from "../publishedReport";
import { groupIssuers } from "./group";

const entry = (id: string, date: string): CatalogueRun => ({
  id,
  name: "Delta SA",
  issuer: "Delta SA",
  title: "Full credit assessment",
  date,
  sector: "",
  period: "FY2025",
  metrics: {},
});

const UNVERIFIED: LibraryRun = {
  folder: "d-1",
  issuerKey: "delta",
  pathway: "credit_snapshot",
  publicationVerified: false,
  lead: null,
  assessmentScope: "unverified",
  publishedAt: null,
};

const OLDER_VERIFIED: LibraryRun = {
  folder: "d-0",
  issuerKey: "delta",
  pathway: "covenant_refinancing",
  publicationVerified: true,
  assessmentScope: "standard",
};

const alone: LibraryIndex = {
  catalogue: { real: [entry("d-1", "2026-03-31")] },
  workspace: { runs: { d1: UNVERIFIED } },
};

const besideVerified: LibraryIndex = {
  catalogue: { real: [entry("d-1", "2026-03-31"), entry("d-0", "2025-03-31")] },
  workspace: { runs: { d1: UNVERIFIED, d0: OLDER_VERIFIED } },
};

it("unverified run state", () => {
  for (const [index, pathway] of [
    [alone, "all"],
    [alone, "Full credit assessment"],
    [besideVerified, "all"],
  ] as const) {
    const [row] = groupIssuers(index, pathway);
    expect(row?.newest.id).toBe("d-1");
    expect.soft(row?.state, pathway).not.toBe("Delivered");
    expect.soft(row?.state, pathway).toBe("Unverified");
  }
});

it("keeps Delivered for a verified assessment and Test preview in a preview", () => {
  const verified: LibraryRun = {
    ...UNVERIFIED,
    publicationVerified: true,
    assessmentScope: "standard",
    lead: {
      module: "CP-2",
      output: "d-1/CP-2.md",
      sha256: "a".repeat(64),
      line: 1,
      text: "Stable.",
    },
  };
  const [row] = groupIssuers({ ...alone, workspace: { runs: { d1: verified } } });
  expect(row?.state).toBe("Delivered");
  expect(groupIssuers({ ...alone, preview: { reason: "test" } })[0]?.state).toBe("Test preview");
});
