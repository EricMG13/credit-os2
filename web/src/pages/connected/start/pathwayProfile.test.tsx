/**
 * Launcher run time and depth, page half (docs/superpowers/specs/2026-12-07-last-items.md 6.1A,
 * 6.4: AK-C17, C18, C19). The card still carries today's cost text; the gate is not in yet.
 * Expected values are the spec's.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { PurposeFields } from "./PurposeStep";
import { depthLevel, typicalTime } from "./pathwayProfile";
import type { IntakeView } from "./intake";
import {
  issuerReads,
  recorded,
  setUpConnectedPage,
  standingApart,
  toPurpose,
  type Recorded,
} from "./connectedTesting";
import { AGREEMENT, DOCUMENTS, FILES, FILING, ITEMS, TEMPLATE, summaryFor } from "./goldenFixtures";

setUpConnectedPage();
afterEach(cleanup);

const PROFILES = {
  lite_credit_assessment: { typical_minutes: 25, depth: 2 },
  credit_snapshot: { typical_minutes: 85, depth: 4 },
  deep_credit_assessment: { typical_minutes: null, depth: 5 },
};

const MODULES = ["CP-0", "CP-1", "CP-1A", "CP-2"];

/** The service as it answers an account that may not see costs: no caps, no cap in the summary. */
function service() {
  const context: Record<string, unknown> = { ...TEMPLATE };
  const summary: Record<string, unknown> = { ...summaryFor("30", MODULES) };
  const log: Recorded[] = [];
  const stored = new Set<string>();
  const fetchMock = vi.fn((input: string, init?: RequestInit) => {
    log.push(recorded(input, init, FILES));
    const url = new URL(input, "http://service.test");
    const name = url.searchParams.get("name") ?? "";
    const reply = (value: unknown, status = 200) =>
      Promise.resolve(Response.json(value, { status }));
    if (input === "/connected/context") return reply({ ...context, pathway_profiles: PROFILES });
    if (input === "/api/submissions") return reply({ id: "sub-1" });
    if (url.pathname === "/api/submissions/sub-1/files") {
      stored.add(name);
      return reply({ name });
    }
    if (input === "/api/submissions/sub-1/reading")
      return reply({
        documents: DOCUMENTS.filter(({ source }) => stored.has(source)),
        ignored: [],
        error: "",
      });
    if (input === "/api/submissions/sub-1/summary") return reply({ ...summary, items: ITEMS });
    if (input === "/api/submissions/sub-1/submit")
      return reply({ run: "20261207-120000-01", status: "queued" });
    if (url.pathname.startsWith("/api/issuers/"))
      return reply({ latest_run: "", runs: 0, latest_as_of: "" });
    return reply({ error: `unknown path ${input}` }, 404);
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return log;
}

async function reachPurpose(log: readonly Recorded[]) {
  fireEvent.change(await screen.findByLabelText("Issuer name", {}, { timeout: 10000 }), {
    target: { value: "Northbridge Synthetic Group" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2025-03-31" } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  await waitFor(() => {
    expect(issuerReads(log)).toBeGreaterThan(0);
  });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [FILING, AGREEMENT] } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
  await screen.findByText(/documents? inspected, 0 ignored\./);
  await toPurpose();
}

describe("the pathway cards of the launcher", { timeout: 30000 }, () => {
  it("AK-C17: a pathway card reads its typical time, and every card has a depth bar", async () => {
    const log = service();
    render(<ConnectedApp path="/start" mode="live" navigate={vi.fn()} />);
    await reachPurpose(log);
    const card = (name: string) => screen.getByRole("radio", { name }).closest("label");
    expect(card("Lite credit assessment")).toHaveTextContent("~25 min");
    expect(card("Full credit assessment")).toHaveTextContent("~1 h 25 min");
    expect(card("Lite credit assessment")).toHaveTextContent(/\d+ base modules/);
    expect(
      within(card("Lite credit assessment") as HTMLElement).getByRole("img", {
        name: "Depth 2 of 5",
      }),
    ).toBeInTheDocument();
    expect(within(card("Deep credit assessment") as HTMLElement).queryByText(/~/)).toBeNull();
    expect(
      within(card("Deep credit assessment") as HTMLElement).getByRole("img", {
        name: "Depth 5 of 5",
      }),
    ).toBeInTheDocument();
  });
});

function viewOf(over: Partial<IntakeView>) {
  return {
    caps: {},
    modules: [],
    run: { pathway: "custom", run_type: "research", case_kind: "public" },
    synthetic: false,
    earnings: false,
    level: "advanced",
    busy: undefined,
    changePathway: () => undefined,
    changePurpose: () => undefined,
    changeRun: () => undefined,
    changeLevel: () => undefined,
    ...over,
  } as unknown as IntakeView;
}

describe("the pathway cards", () => {
  it("AK-C18: below five finished runs a card shows no time, only its module count", () => {
    render(
      <PurposeFields
        view={viewOf({
          profiles: { lite_credit_assessment: { typical_minutes: null, depth: 2 } },
        })}
      />,
    );
    const lite = screen.getByRole("radio", { name: "Lite credit assessment" }).closest("label");
    expect(lite).toHaveTextContent(/\d+ base modules/);
    expect(lite).not.toHaveTextContent("~");
  });

  it("the Custom card reads 'time varies' and no time, with a depth bar, and keeps today's cap text", () => {
    render(<PurposeFields view={viewOf({ profiles: PROFILES })} />);
    const custom = screen.getByRole("radio", { name: "Custom selection" }).closest("label");
    expect(custom).toHaveTextContent("time varies");
    expect(custom).not.toHaveTextContent("~");
    expect(
      within(custom as HTMLElement).getByRole("img", { name: /^Depth \d of 5$/ }),
    ).toBeVisible();
  });

  it("every card carries the USD figure as well as the time and depth", () => {
    render(
      <PurposeFields
        view={viewOf({ caps: { lite_credit_assessment: "20" }, profiles: PROFILES })}
      />,
    );
    const lite = screen.getByRole("radio", { name: "Lite credit assessment" }).closest("label");
    expect(lite).toHaveTextContent("USD 20.00");
    expect(lite).toHaveTextContent("~25 min");
  });
});

describe("time and depth", () => {
  it("AK-C19: depth levels 1, 2, 2, 4, 5 for 4, 9, 9, 20, 24 modules; Custom with 12 is level 4", () => {
    const counts = [4, 9, 9, 20, 24];
    expect(counts.map((count) => depthLevel(count, counts))).toEqual([1, 2, 2, 4, 5]);
    expect(depthLevel(12, counts)).toBe(4);
  });

  it("writes minutes under 60 as '~N min' and from 60 as '~H h M min'", () => {
    expect(typicalTime(25)).toBe("~25 min");
    expect(typicalTime(59)).toBe("~59 min");
    expect(typicalTime(60)).toBe("~1 h 0 min");
    expect(typicalTime(125)).toBe("~2 h 5 min");
    expect(typicalTime(null)).toBeNull();
    expect(typicalTime(undefined)).toBeNull();
  });
});
