/**
 * S5-T5d-e answer key (controller-owned; the implementer does not edit it).
 * Ruling R2-Q1 / C-O22: an issuer the RV book does not hold (reply `sectorReason` "no RV book row")
 * has Sector L1 and L2 "Unclassified"; its expanded runs row draws "Run sector: <sector>", the newest
 * run's catalogue sector as written, and only for that reason. Expected texts are literals.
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

describe("S5-T5d-e key: run sector for an issuer the RV book does not hold", () => {
  it("1: configured desk, no RV book row: Run sector drawn once; L1 and L2 read Unclassified", async () => {
    await open(
      reply("configured", { ...UNCLASSIFIED, sectorReason: NO_ROW }, "Industrial Machinery"),
    );
    expect(screen.getAllByText("Run sector: Industrial Machinery")).toHaveLength(1);
    expect(runSectorText()).toHaveLength(1);
    const row = screen.getByRole("rowheader", { name: /Zephyr Quill Holdings/ }).closest("tr");
    if (!row) throw new Error("issuer row not drawn");
    const cells = Array.from(row.querySelectorAll("td")).map((cell) => cell.textContent.trim());
    expect(cells.filter((text) => text.startsWith("Unclassified"))).toHaveLength(2);
  });

  it("2: last good desk: Run sector still drawn", async () => {
    await open(
      reply("last good", { ...UNCLASSIFIED, sectorReason: NO_ROW }, "Industrial Machinery"),
    );
    expect(screen.getAllByText("Run sector: Industrial Machinery")).toHaveLength(1);
  });

  it.each(["matches two issuers", "market data off"])(
    "3: reason %s: no Run sector",
    async (reason) => {
      await open(
        reply("configured", { ...UNCLASSIFIED, sectorReason: reason }, "Industrial Machinery"),
      );
      expect(runSectorText()).toHaveLength(0);
      expect(screen.queryByText(/Industrial Machinery/)).toBeNull();
    },
  );

  it("4: held issuer with real sectors and no reason: no Run sector", async () => {
    await open(
      reply("configured", { sectorL1: "Technology", sectorL2: "Software" }, "Industrial Machinery"),
    );
    expect(runSectorText()).toHaveLength(0);
  });

  it.each(["", "   ", undefined])(
    "5: no RV row but run sector %j: no Run sector",
    async (sector) => {
      await open(reply("configured", { ...UNCLASSIFIED, sectorReason: NO_ROW }, sector));
      expect(runSectorText()).toHaveLength(0);
    },
  );

  it("6: desk not configured: no Run sector", async () => {
    await open(reply("not configured", undefined, "Industrial Machinery"));
    expect(runSectorText()).toHaveLength(0);
  });

  it("7: not expanded: Run sector not drawn", async () => {
    await open(
      reply("configured", { ...UNCLASSIFIED, sectorReason: NO_ROW }, "Industrial Machinery"),
      false,
    );
    expect(runSectorText()).toHaveLength(0);
  });
});
