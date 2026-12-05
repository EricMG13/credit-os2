/** Audit S4 (E-ST-01): the Start page says a no-cost test fetches no holdings, and a live run does not. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { StartRun } from "../StartRun";

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const index = { as_of: null, stored_at: null, positions: null, failure: null, error: null };
const NOTE = "A no-cost test fetches no holdings.";

function serve() {
  const answer = (path: string) =>
    path === "/connected/context"
      ? {
          run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          submission_caps_usd: { credit_snapshot: "30" },
        }
      : path.startsWith("/api/reference-portfolios")
        ? {
            portfolios: [
              { ...index, key: "lvln", name: "Loan index fund (LVLN)", fetchable: true },
              { ...index, key: "clo", name: "CLO portfolio", fetchable: false },
            ],
          }
        : { latest_run: "", runs: 0, latest_as_of: "" };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => Promise.resolve(Response.json(answer(path)))),
  );
}

it.each([
  ["synthetic", 1],
  ["live", 0],
] as const)("a %s Start page shows the no-fetch note %i time(s)", async (mode, shown) => {
  serve();
  render(<StartRun mode={mode} navigate={vi.fn()} />);
  const lines = await screen.findAllByText("Loan index fund (LVLN)", {}, { timeout: 4000 });
  expect(lines).toHaveLength(1);
  expect(screen.queryAllByText(NOTE)).toHaveLength(shown);
});
