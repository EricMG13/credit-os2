// The whole replayed TDG CP-3C handoff, verbatim (fixtures/cp3c_tdg_replay.md).
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { refinancingPage } from "./refinancing.fixture";
import { fixtureEntry } from "./markdown.fixture";

afterEach(cleanup);

it("labels a path's second field with the handoff's own column name, Likelihood Direction", () => {
  const entry = fixtureEntry(
    "CP-3C",
    path.resolve(import.meta.dirname, "fixtures", "cp3c_tdg_replay.md"),
  );
  render(refinancingPage(entry));
  const paths = within(screen.getByRole("region", { name: "Liability-management paths" }));
  const written = within(paths.getByRole("list", { name: "Paths without both assessed levels" }));
  expect(written.getAllByText(/Likelihood direction/).length).toBeGreaterThan(0);
  expect(paths.getByRole("table").querySelector("td a")).toBeNull();
});
