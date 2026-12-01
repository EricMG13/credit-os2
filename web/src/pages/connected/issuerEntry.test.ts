import { describe, expect, it } from "vitest";
import {
  isIssuerAssessment,
  issuerGroups,
  issuerPassageBody,
  leadIdentity,
  relatedIssuerReports,
  selectIssuerEntry,
} from "./issuerEntry";
import type { CatalogueRun, LibraryIndex, LibraryRun } from "./publishedReport";
import { groupIssuers } from "./libraryRows/group";

const SHA = "a".repeat(64);
function caseRun(folder: string, date: string, fields: Partial<LibraryRun> = {}) {
  const catalogue: CatalogueRun = {
    id: folder,
    name: "Acme Credit",
    issuer: "Acme",
    title: "Full credit assessment",
    date,
    sector: "Industrials",
    period: "FY25",
    metrics: {},
  };
  const run: LibraryRun = {
    folder,
    issuerKey: "acme",
    pathway: "credit_snapshot",
    publicationVerified: true,
    assessmentScope: "standard",
    publishedAt: null,
    lead: {
      module: "CP-2",
      output: folder + "/credit",
      sha256: SHA,
      line: 24,
      text: "Debt service remains supported.",
    },
    ...fields,
  };
  return { catalogue, run };
}

describe("issuer entry", () => {
  it("retains the lead's confidence and conditions while removing the Evidence-only routing clause", () => {
    expect(
      issuerPassageBody(
        "Confidence is Medium; the specific evidence restrictions are recorded in the gaps ledger. Cash is limited to the parent.\nBasis: filing.pdf",
      ),
    ).toBe("Confidence is Medium. Cash is limited to the parent.");
  });

  it("keeps a market paragraph with a potential action out of the issuer lead", () => {
    const { run } = caseRun("market", "2026-01-01", {
      pathway: "relative_value",
      lead: {
        module: "CP-3D",
        output: "market/market-view",
        sha256: SHA,
        line: 24,
        text: "The 2029 note is our preferred instrument at 98.",
      },
    });
    expect(leadIdentity(run)).toBeUndefined();
  });

  it("stands the issuer's latest published run, whatever its pathway (R18-11)", () => {
    const full = caseRun("full", "2026-01-01");
    const deep = caseRun("deep", "2026-02-01", { pathway: "deep_credit_assessment" });
    const purpose = caseRun("earnings", "2026-04-01", { pathway: "earnings_update" });
    const partial = caseRun("partial", "2026-03-01", { assessmentScope: "partial" });
    const entries = [purpose, partial, deep, full];
    expect(selectIssuerEntry(entries)).toBe(purpose);
    expect(selectIssuerEntry([purpose])).toBe(purpose);
    expect(
      relatedIssuerReports(entries, deep).map(({ catalogue, timing }) => [catalogue.id, timing]),
    ).toEqual([
      ["earnings", "Newer report"],
      ["partial", "Newer report"],
    ]);
  });

  it("stands the latest admitted run, a partial or unreadable-lead one included (R18-11)", () => {
    const legacy = caseRun("legacy", "2026-04-01", { publicationVerified: undefined });
    const partial = caseRun("partial", "2026-03-01", { assessmentScope: "partial" });
    const lite = caseRun("lite", "2026-01-01", { pathway: "lite_credit_assessment" });
    const missing = caseRun("unknown", "2026-05-01", { lead: null });
    expect(selectIssuerEntry([legacy, lite, partial, missing])).toBe(missing);
    expect(selectIssuerEntry([legacy, lite, partial])).toBe(legacy);
    expect(selectIssuerEntry([legacy, partial, missing])).toBe(missing);
  });

  it("opens a credit screening when it is the only report, and never counts it as an issuer assessment", () => {
    const screen = caseRun("screen", "2026-05-01", {
      pathway: "credit_screening",
      lead: {
        module: "CP-L10",
        output: "screen/credit-screening",
        sha256: SHA,
        line: 24,
        text: "Liquidity is adequate; earnings and refinancing need a full assessment.",
      },
    });
    expect(isIssuerAssessment(screen.run)).toBe(false);
    expect(selectIssuerEntry([screen])).toBe(screen);
  });

  it("stands a newer credit screening over an older Full or Lite assessment (R18-11)", () => {
    const screen = caseRun("screen", "2026-05-01", { pathway: "credit_screening" });
    const lite = caseRun("lite", "2026-01-01", { pathway: "lite_credit_assessment" });
    const full = caseRun("full", "2026-02-01");
    expect(selectIssuerEntry([screen, lite])).toBe(screen);
    expect(selectIssuerEntry([screen, lite, full])).toBe(screen);
  });

  describe("a custom run (PR 7a: Deep's modules, chosen by the analyst)", () => {
    const custom = (folder: string, date: string, fields: Partial<LibraryRun> = {}) =>
      caseRun(folder, date, {
        pathway: "custom",
        ...fields,
      });

    it("is an issuer assessment when its scope is standard and a credit view is published", () => {
      expect(isIssuerAssessment(custom("c", "2026-01-01").run)).toBe(true);
      expect(
        isIssuerAssessment(custom("p", "2026-01-01", { assessmentScope: "partial" }).run),
      ).toBe(false);
      expect(isIssuerAssessment(custom("n", "2026-01-01", { lead: null }).run)).toBe(false);
      expect(
        isIssuerAssessment(custom("u", "2026-01-01", { assessmentScope: "unverified" }).run),
      ).toBe(false);
    });

    it("is listed as delivered under its own pathway name", () => {
      const { catalogue, run } = custom("c", "2026-01-01");
      const index: LibraryIndex = {
        catalogue: { real: [catalogue] },
        workspace: { runs: { c: run } },
      };
      const [group] = groupIssuers(index);
      expect(group?.pathway).toBe("Custom selection");
      expect(group?.state).toBe("Delivered");
    });

    it("stands when it is the latest published run, and not when a newer report exists (R18-11)", () => {
      const chosen = custom("c", "2026-06-01");
      const purpose = caseRun("earnings", "2026-05-01", { pathway: "earnings_update" });
      const full = caseRun("full", "2026-01-01");
      const lite = caseRun("lite", "2026-02-01", { pathway: "lite_credit_assessment" });
      expect(selectIssuerEntry([purpose, chosen])).toBe(chosen);
      expect(selectIssuerEntry([purpose, chosen, lite, full])).toBe(chosen);
      const newerPurpose = caseRun("earnings-new", "2026-07-01", { pathway: "earnings_update" });
      expect(selectIssuerEntry([newerPurpose, chosen, full])).toBe(newerPurpose);
    });

    it("with a blocked Fundamental credit is not an assessment: another module's lead is published", () => {
      const blocked = custom("b", "2026-06-01", {
        lead: { module: "CP-1A", output: "b/CP-1A", sha256: SHA, line: 4, text: "Governance." },
      });
      expect(isIssuerAssessment(blocked.run)).toBe(false);
      const newer = caseRun("cov", "2026-07-01", { pathway: "covenant_refinancing" });
      expect(selectIssuerEntry([newer, blocked])).toBe(newer);
    });

    it("without Fundamental credit ranks as the purpose reports do: by as-of date alone", () => {
      const covenant = custom("c", "2026-06-01", {
        lead: { module: "CP-4", output: "c/CP-4", sha256: SHA, line: 4, text: "Headroom is thin." },
      });
      expect(isIssuerAssessment(covenant.run)).toBe(false);
      const newer = caseRun("cov", "2026-07-01", { pathway: "covenant_refinancing" });
      const older = caseRun("cov-old", "2026-05-01", { pathway: "covenant_refinancing" });
      // The newer purpose report is the entry, as it would be against another purpose report.
      expect(selectIssuerEntry([covenant, newer])).toBe(newer);
      expect(selectIssuerEntry([older, covenant])).toBe(covenant);
      // An older custom run with Fundamental credit no longer outranks a newer report.
      const credit = custom("k", "2026-01-01");
      expect(selectIssuerEntry([newer, covenant, credit])).toBe(newer);
      const [group] = groupIssuers({
        catalogue: { real: [covenant.catalogue] },
        workspace: { runs: { c: covenant.run } },
      });
      expect(group?.state).toBe("Partial");
    });

    it("is not preferred when its scope is partial", () => {
      const partial = custom("c", "2026-06-01", { assessmentScope: "partial" });
      const purpose = caseRun("earnings", "2026-07-01", { pathway: "earnings_update" });
      expect(selectIssuerEntry([purpose, partial])).toBe(purpose);
    });
  });

  it("puts unknown analysis dates after valid dates and applies one tie rule to the whole date", () => {
    const invalid = caseRun("impossible", "2026-02-30");
    const first = caseRun("a-first-folder", "2026-02-20", {
      publishedAt: "2026-03-31T00:00:00.000001+00:00",
    });
    const latest = caseRun("b-latest", "2026-02-20", {
      publishedAt: "2026-03-31T00:00:00.000002Z",
    });
    const unknownTime = caseRun("c-unknown-time", "2026-02-20");
    expect(selectIssuerEntry([invalid, first, latest])).toBe(latest);
    expect(selectIssuerEntry([latest, unknownTime, invalid, first])).toBe(first);
    const related = relatedIssuerReports([first, invalid, latest, unknownTime], first);
    expect(related.map(({ catalogue, timing }) => [catalogue.id, timing])).toEqual([
      ["b-latest", "Newer report"],
      ["c-unknown-time", "Same as-of date"],
    ]);
  });

  it("groups only by canonical issuer and refuses ambiguous folder records", () => {
    const first = caseRun("first", "2026-01-01");
    const second = caseRun("second", "2026-01-02", { issuerKey: "different-issuer" });
    const unkeyed = caseRun("unkeyed", "2026-01-03", { issuerKey: null });
    const duplicate = caseRun("duplicate", "2026-01-04");
    const index: LibraryIndex = {
      catalogue: { real: [first, second, unkeyed, duplicate].map(({ catalogue }) => catalogue) },
      workspace: {
        runs: {
          a: first.run,
          b: second.run,
          c: unkeyed.run,
          d: duplicate.run,
          e: { ...duplicate.run },
        },
      },
    };
    expect(
      [...issuerGroups(index).values()].map((group) =>
        group.map(({ catalogue, run }) => [catalogue.id, run?.folder]),
      ),
    ).toEqual([
      [["first", "first"]],
      [["second", "second"]],
      [["unkeyed", "unkeyed"]],
      [["duplicate", undefined]],
    ]);
  });
});
