// T-WRP2-070-S01. A synthetic CP-3 peer table under "Descriptive peer and benchmark evidence" in
// the shape leads/cp3.test.tsx replays: a comparator cell with an instrument code and a Source cell
// naming a file.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { evidenceHref, evidenceToken, type Snapshot } from "../publishedReport";
import { entry, section, table } from "./overview/rows.fixture";
import { PublishedTraceProvider } from "./PublishedTrace";
import { PeerLevels, peerLevels } from "./Securities";

afterEach(cleanup);

const made = () => {
  const output = entry(
    "CP-3",
    [],
    [
      section(
        "Descriptive peer and benchmark evidence",
        10,
        table(
          11,
          ["Comparator and exact row identity", "Terms and metric", "Source"],
          [["Synthetic peer B1 / BL4793859", "1L senior secured; YTM 5.6%", "x.md, page 1"]],
        ),
      ),
    ],
  );
  output.output.sha256 = "a".repeat(64);
  return output;
};
const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

describe("F-WRP2-070", () => {
  it("identifiers and file names stay off the comparables", () => {
    const output = made();
    const peers = peerLevels(output);
    if (!peers) throw new Error("no peer table read");
    const folder = output.output.id.split("/")[0] ?? "";
    render(
      <PublishedTraceProvider
        snapshot={snapshot}
        folder={folder}
        entries={[output]}
        route="modules"
      >
        <PeerLevels
          peers={peers}
          href={(line) => evidenceHref(folder, evidenceToken(output, line))}
        />
      </PublishedTraceProvider>,
    );
    const tile = screen.getByRole("region", { name: "Comparables" });
    expect(tile).toHaveTextContent("Synthetic peer B1");
    const drawn = tile.innerHTML;
    const [control] = within(tile).getAllByRole("button", {
      name: /^Show sources for Synthetic peer B1/,
    });
    if (!control) throw new Error("no row trace");
    fireEvent.click(control);
    const drawer = screen.getByRole("dialog");
    expect(drawer).toHaveTextContent("BL4793859");
    expect(drawer).toHaveTextContent("x.md, page 1");
    expect(drawn).not.toMatch(/x\.md|BL4793859/);
  });
});
