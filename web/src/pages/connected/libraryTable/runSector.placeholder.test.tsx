/**
 * S5-T5d-e round 1 (implementer test): the store writes the placeholder "Unclassified" as a run's
 * catalogue sector when it has none (`coverage_peers._PLACEHOLDER_SECTOR`); that is "no sector
 * stated", so no Run sector line is drawn (same rule as `coverage/model.ts` `sectorStated`).
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

type Entry = { sectorL1: string; sectorL2?: string; sectorReason?: string };

const NO_ROW = "no RV book row";
const UNCLASSIFIED: Entry = { sectorL1: "Unclassified", sectorL2: "Unclassified" };

function reply(desk: string, entry: Entry | undefined, sector: string | undefined) {
  const run: Record<string, unknown> = {
    id: "run-zq",
    name: "Zephyr Quill Holdings",
    issuer: "Zephyr Quill Holdings",
    title: "Full credit assessment",
    date: "2025-03-31",
    period: "FY24",
    metrics: {},
  };
  if (sector !== undefined) run["sector"] = sector;
  return {
    catalogue: { real: [run] },
    workspace: {
      runs: {
        zq: {
          folder: "run-zq",
          issuerKey: "zq",
          pathway: "full_credit_assessment",
          publicationVerified: true,
          publishedAt: "2025-04-01T00:00:00Z",
        },
      },
    },
    rv: { desk, issuers: entry === undefined ? {} : { zq: entry } },
  };
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

async function open(body: object, expand = true) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(body))),
  );
  render(<ReportLibrary />);
  const toggle = await screen.findByRole("button", { name: "Show runs of Zephyr Quill Holdings" });
  if (expand) fireEvent.click(toggle);
}

const runSectorText = () => screen.queryAllByText(/Run sector/);

describe("S5-T5d-e round 1: a placeholder run sector is not a stated sector", () => {
  it.each(["Unclassified", " unclassified ", "UNCLASSIFIED"])(
    "run sector %j for an issuer with no RV book row draws no Run sector",
    async (sector) => {
      await open(reply("configured", { ...UNCLASSIFIED, sectorReason: NO_ROW }, sector));
      expect(runSectorText()).toHaveLength(0);
    },
  );
});
