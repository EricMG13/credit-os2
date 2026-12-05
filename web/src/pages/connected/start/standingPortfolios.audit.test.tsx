/**
 * Audit S4 (E-ST-01, E-ST-09b): on a fresh root the standing portfolios are listed and nothing is
 * fetched until the analyst presses "Fetch latest holdings"; at most one result or failure alert
 * is shown per portfolio, the latest. The service is SYNTHETIC: its first fetch would be refused
 * and recorded as a failure, as the no-cost test's service does. Words are written by hand.
 */
import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { StandingPortfolio } from "../api";
import { recorded, type Recorded } from "./connectedTesting";
import { useStandingPortfolios } from "./standingPortfoliosModel";
import { StandingPortfolios } from "./StandingPortfolios";

afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

const BASE = "/api/reference-portfolios";
const LVLN = "Loan index fund (LVLN)";
const JNK = "High-yield bond fund (JNK)";
const none = { as_of: null, stored_at: null, positions: null, failure: null, error: null };
const CLO_NONE: StandingPortfolio = {
  ...none,
  key: "clo",
  name: "CLO portfolio",
  fetchable: false,
};
const LVLN_NONE: StandingPortfolio = { ...none, key: "lvln", name: LVLN, fetchable: true };
const JNK_NONE: StandingPortfolio = { ...none, key: "jnk", name: JNK, fetchable: true };
const REFUSED = "a synthetic run fetches nothing";
const failedWith = (entry: StandingPortfolio): StandingPortfolio => ({
  ...entry,
  failure: { message: `${entry.name}: ${REFUSED}.`, at: "2026-12-04T09:00:00+00:00" },
});

/** A fresh synthetic root: listing is clean; an ensure call would record the refusal. */
function freshRoot(extra: Record<string, unknown[]> = {}) {
  const log: Recorded[] = [];
  let ensured = false;
  const routes: Record<string, unknown[]> = {
    [`POST ${BASE}/ensure`]: [
      () => {
        ensured = true;
        return Response.json({
          portfolios: [CLO_NONE, failedWith(LVLN_NONE), failedWith(JNK_NONE)],
        });
      },
    ],
    ...extra,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const entry = recorded(input, init, []);
      log.push(entry);
      if (entry.method === "GET" && input === BASE)
        return Promise.resolve(
          Response.json({
            portfolios: ensured
              ? [CLO_NONE, failedWith(LVLN_NONE), failedWith(JNK_NONE)]
              : [CLO_NONE, LVLN_NONE, JNK_NONE],
          }),
        );
      const answers = routes[`${entry.method} ${input}`];
      const answer = answers?.[0];
      if (typeof answer === "function") return Promise.resolve((answer as () => Response)());
      if (answer) return Promise.resolve(Response.json(answer));
      return Promise.resolve(Response.json({ error: "unknown path" }, { status: 404 }));
    }),
  );
  return log;
}

function Standing() {
  return <StandingPortfolios view={useStandingPortfolios()} />;
}

/** The list item of a portfolio, found by its name. */
const lineOf = async (name: string) => (await screen.findByText(name)).closest("li") as HTMLElement;

describe("a fresh root (E-ST-01)", () => {
  it("lists each index portfolio as not yet available and asks for no fetch on opening", async () => {
    const log = freshRoot();
    render(
      <StrictMode>
        <Standing />
      </StrictMode>,
    );
    expect(await lineOf(LVLN)).toHaveTextContent(`${LVLN}Not yet available`);
    expect(await lineOf(JNK)).toHaveTextContent(`${JNK}Not yet available`);
    await waitFor(() => {
      expect(screen.queryByText(/Loading the standing portfolios/)).toBeNull();
    });
    expect(log.filter(({ method }) => method === "POST")).toEqual([]);
    expect(screen.queryByText(/The last fetch failed/)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: `Fetch latest holdings: ${LVLN}` })).toBeEnabled();
  });

  it("says a no-cost test fetches no holdings, plainly, on each index portfolio only", async () => {
    freshRoot();
    function Synthetic() {
      return <StandingPortfolios view={useStandingPortfolios(true)} />;
    }
    render(<Synthetic />);
    const note = "A no-cost test fetches no holdings.";
    expect(await lineOf(LVLN)).toHaveTextContent(note);
    expect(await lineOf(JNK)).toHaveTextContent(note);
    expect(await lineOf("CLO portfolio")).not.toHaveTextContent(note);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: `Fetch latest holdings: ${LVLN}` })).toBeDisabled();
    expect(screen.getByRole("button", { name: `Fetch latest holdings: ${JNK}` })).toBeDisabled();
  });

  it("shows a failure only after the analyst pressed the fetch", async () => {
    freshRoot({
      [`POST ${BASE}/lvln/refresh`]: [
        {
          ...{ outcome: "failed", as_of: null, file_as_of: null },
          ...{ message: `${LVLN}: ${REFUSED}.`, columns_gained: [], columns_lost: [] },
          portfolios: [CLO_NONE, failedWith(LVLN_NONE), JNK_NONE],
        },
      ],
    });
    render(<Standing />);
    const line = await lineOf(LVLN);
    fireEvent.click(within(line).getByLabelText(`Fetch latest holdings: ${LVLN}`));
    const alert = await within(line).findByRole("alert");
    expect(alert.textContent).toBe("The fetch failed. Nothing was replaced.");
    expect(line.textContent).toContain(`The last fetch failed: ${LVLN}: ${REFUSED}.`);
    expect(await lineOf(JNK)).not.toHaveTextContent("The last fetch failed");
  });
});

describe("one alert per portfolio, the latest (E-ST-09b)", () => {
  const BAD = new File(["x"], "notes.txt", { type: "text/plain" });

  it("removes the previous alert when a new action starts and shows only the latest", async () => {
    let finish: (value: Response) => void = () => undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        if (method === "GET")
          return Promise.resolve(Response.json({ portfolios: [CLO_NONE, LVLN_NONE, JNK_NONE] }));
        if (method === "POST" && input === `${BASE}/lvln/refresh`)
          return new Promise<Response>((resolve) => {
            finish = resolve;
          });
        return Promise.resolve(Response.json({ error: "unknown path" }, { status: 404 }));
      }),
    );
    render(<Standing />);
    const line = await lineOf(LVLN);
    fireEvent.change(within(line).getByLabelText<HTMLInputElement>(`Files for ${LVLN}`), {
      target: { files: [BAD] },
    });
    const first = await within(line).findByRole("alert");
    expect(first).toHaveTextContent("notes.txt is not a CSV or Excel file.");
    fireEvent.click(within(line).getByRole("button", { name: `Fetch latest holdings: ${LVLN}` }));
    await waitFor(() => {
      expect(within(line).getByRole("status")).toHaveTextContent("Fetching the latest holdings…");
    });
    expect(within(line).queryByRole("alert")).toBeNull();
    finish(Response.json({ error: "The fund manager's site did not answer." }, { status: 502 }));
    const latest = await within(line).findByRole("alert");
    expect(within(line).getAllByRole("alert")).toHaveLength(1);
    expect(latest).toHaveTextContent(
      "The fund manager's site did not answer. Nothing was replaced.",
    );
    expect(line).not.toHaveTextContent("is not a CSV or Excel file");
  });
});
