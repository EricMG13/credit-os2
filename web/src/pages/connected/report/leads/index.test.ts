import { describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { readModuleSlots } from "../moduleSlotRows";
import { CREDIT_LEADS } from "./credit";
import { DECISION_LEADS } from "./decision";
import { FINANCIAL_LEADS } from "./financials";
import { leadFor } from "./index";
import { unfilledSlotRows } from "./kit/unfilledSlots";
import { slotLeadFor } from "./slotLeads";
import { STRUCTURE_LEADS } from "./structure";
import type { LeadProps } from "./types";

function moduleProps(module: string, sections: Section[], established = true): LeadProps {
  const entry = {
    selected: true,
    output: {
      id: `r/${module}.md`,
      module,
      label: module,
      href: "",
      sha256: "a".repeat(64),
      state: { established },
    },
    sections,
  } as unknown as OutputEntry;
  const run = {
    folder: "r",
    issuer: "I",
    asOf: "2026-10-31",
    pathway: null,
  } as unknown as PublishedRun;
  const snapshot = {
    chips: {},
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  } as unknown as Snapshot;
  const view = { entries: [entry] } as unknown as ReportView;
  return { snapshot, run, view, entry, entryIndex: 0 };
}

function expectSlotParity(module: "CP-3" | "CP-2G", cases: readonly LeadProps[]) {
  for (const props of cases) {
    const fromLead = unfilledSlotRows(module, readModuleSlots(props, leadFor(module)) ?? []);
    const fromSlotLead = unfilledSlotRows(
      module,
      readModuleSlots(props, slotLeadFor(module)) ?? [],
    );
    expect(fromSlotLead).toEqual(fromLead);
  }
}

it("returns no lead for a module that has none, including an inherited object key", () => {
  expect(leadFor("CP-UNKNOWN")).toBeUndefined();
  expect(leadFor("toString")).toBeUndefined();
  expect(slotLeadFor("CP-UNKNOWN")).toBeUndefined();
  expect(slotLeadFor("toString")).toBeUndefined();
});

describe("slotLeadFor parity with leadFor", () => {
  it("covers every module key registered in leads/index.ts", () => {
    const allModules = Object.keys({
      ...FINANCIAL_LEADS,
      ...CREDIT_LEADS,
      ...STRUCTURE_LEADS,
      ...DECISION_LEADS,
    });
    for (const module of allModules) {
      expect(slotLeadFor(module)).toBeDefined();
      if (module !== "CP-3" && module !== "CP-2G") {
        expect(slotLeadFor(module)).toBe(leadFor(module));
      }
    }
    expect(slotLeadFor("CP-L10", "credit_screening")).toBe(leadFor("CP-L10", "credit_screening"));
    expect(slotLeadFor("CP-L10")).toBe(leadFor("CP-L10"));
  });

  it("produces identical CP-3 unfilledSlotRows on populated and drawsNothing entries", () => {
    expectSlotParity("CP-3", [
      moduleProps("CP-3", [
        {
          heading: "Key findings",
          level: 3,
          line: 5,
          blocks: [{ type: "text", line: 6, end: 6, text: "Senior secured coverage is 2.1x." }],
        },
      ]),
      moduleProps("CP-3", [
        {
          heading: "Overview",
          level: 3,
          line: 5,
          blocks: [{ type: "text", line: 6, end: 6, text: "No findings section here." }],
        },
      ]),
      moduleProps("CP-3", [], false),
    ]);
  });

  it("produces identical CP-2G unfilledSlotRows on populated, findings-only, and drawsNothing entries", () => {
    expectSlotParity("CP-2G", [
      moduleProps("CP-2G", [
        {
          heading: "Forecast inputs",
          level: 3,
          line: 2,
          blocks: [{ type: "text", line: 3, end: 3, text: "Revenue growth 4%." }],
        },
        {
          heading: "Key findings",
          level: 3,
          line: 5,
          blocks: [{ type: "text", line: 6, end: 6, text: "Leverage declines to 3.4x." }],
        },
      ]),
      moduleProps("CP-2G", [
        {
          heading: "Key findings",
          level: 3,
          line: 5,
          blocks: [{ type: "text", line: 6, end: 6, text: "Findings-only CP-2G output." }],
        },
      ]),
      moduleProps("CP-2G", [
        {
          heading: "Overview",
          level: 3,
          line: 5,
          blocks: [{ type: "text", line: 6, end: 6, text: "No findings section here." }],
        },
      ]),
      moduleProps("CP-2G", [], false),
    ]);
  });
});
