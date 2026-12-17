/**
 * Cost visibility by role, page half (docs/superpowers/specs/2026-12-07-last-items.md 6.1, 6.1A,
 * 6.4: AK-C2, C3, C15). A context reply with no `submission_caps_usd` is an account
 * that may not see costs: the page draws no cap, estimate, meter or "Unavailable", enables Submit
 * once the checks are complete and sends no `X-Shown-Cap`. Expected values are the spec's.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { PurposeFields } from "./PurposeStep";
import type { IntakeView } from "./intake";
import {
  issuerReads,
  recorded,
  setUpConnectedPage,
  standingApart,
  toContext,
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
function nonAdminService() {
  const context: Record<string, unknown> = { ...TEMPLATE };
  delete context.submission_caps_usd;
  const summary: Record<string, unknown> = { ...summaryFor("30", MODULES) };
  delete summary.cap;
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

const NO_FIGURE = /USD|Cap unavailable|Unavailable|[Ss]pending cap/;

describe("an account that may not see costs", { timeout: 30000 }, () => {
  it("AK-C15: Submit is enabled with the checks complete, sends no X-Shown-Cap and the review shows no figure", async () => {
    const log = nonAdminService();
    const navigate = vi.fn();
    render(<ConnectedApp path="/start" mode="live" navigate={navigate} />);
    await reachPurpose(log);
    expect(document.body).not.toHaveTextContent(NO_FIGURE);
    await toContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const limits = await screen.findByRole("region", { name: "Limits to decide" });
    for (const box of within(limits).getAllByRole("checkbox")) fireEvent.click(box);
    fireEvent.click(screen.getByRole("checkbox", { name: /^Approve: I have read this summary/ }));
    expect(document.body).not.toHaveTextContent(NO_FIGURE);
    expect(screen.queryByRole("region", { name: "What it will cost" })).not.toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "Submit run" });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/20261207-120000-01");
    });
    const sent = log.filter(({ path }) => /\/(summary|submit)$/.test(path));
    expect(sent.map(({ path }) => path.split("/").at(-1))).toEqual(["summary", "submit"]);
    for (const call of sent) expect(call.headers).not.toHaveProperty("X-Shown-Cap");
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
  it("AK-C18: below five finished runs a card shows Not yet timed and its module count", () => {
    render(
      <PurposeFields
        view={viewOf({
          showCosts: false,
          profiles: { lite_credit_assessment: { typical_minutes: null, depth: 2 } },
        })}
      />,
    );
    const lite = screen.getByRole("radio", { name: "Lite credit assessment" }).closest("label");
    expect(lite).toHaveTextContent(/\d+ base modules/);
    expect(lite).toHaveTextContent("Not yet timed");
    expect(lite).not.toHaveTextContent("~");
    expect(lite).not.toHaveTextContent(NO_FIGURE);
  });

  it("the Custom card reads 'Time varies' with no cap and no depth bar", () => {
    render(<PurposeFields view={viewOf({ showCosts: false, profiles: PROFILES })} />);
    const custom = screen.getByRole("radio", { name: "Custom selection" }).closest("label");
    expect(custom).toHaveTextContent("Time varies");
    expect(custom).not.toHaveTextContent("~");
    expect(
      within(custom as HTMLElement).queryByRole("img", { name: /^Depth \d of 5$/ }),
    ).toBeNull();
    expect(document.body).not.toHaveTextContent(NO_FIGURE);
  });

  it("cards omit USD figures even when caps are passed without showCosts: false", () => {
    render(
      <PurposeFields
        view={viewOf({ caps: { lite_credit_assessment: "20" }, profiles: PROFILES })}
      />,
    );
    const lite = screen.getByRole("radio", { name: "Lite credit assessment" }).closest("label");
    expect(lite).not.toHaveTextContent(NO_FIGURE);
    expect(lite).toHaveTextContent("~25 min");
  });
});
