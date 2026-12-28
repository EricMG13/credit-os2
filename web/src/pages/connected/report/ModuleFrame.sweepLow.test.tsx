import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import { ModuleHeader } from "./ModuleFrame";
import type { GapReaderRow } from "./gapReader";

afterEach(cleanup);

function header(gapRows: readonly GapReaderRow[]) {
  render(
    <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
      <ModuleHeader
        module={{ id: "CP-1", name: "Financial foundation", state: "Delivered" }}
        bottomLine={null}
        owed={false}
        folder="run"
        gapRows={gapRows}
      />
    </RunContext.Provider>,
  );
}

it("draws no source control when the module has no gap and no limitation row", () => {
  header([]);
  expect(screen.queryByRole("button", { name: /^Sources/u })).toBeNull();
});

it("draws the source control when the module has a limitation row", () => {
  header([
    {
      kind: "limitation",
      module: "CP-1",
      severity: null,
      reason: "One period only.",
      dedupKey: "k",
    },
  ]);
  expect(screen.getByRole("button", { name: "Sources · 1 limitation" })).toBeInTheDocument();
});
