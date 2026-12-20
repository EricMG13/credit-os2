import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as IqApi from "../pages/connected/iq/api";
import type { UnmatchedReply } from "../pages/connected/iq/api";
import { UnmatchedInputs } from "./UnmatchedInputs";

const iq = vi.hoisted(() => ({ enabled: true }));
vi.mock("../pages/connected/iq/api", async (importOriginal) => ({
  ...(await importOriginal<typeof IqApi>()),
  useIqInputs: () => iq.enabled,
}));

const authorA = { name: "Analyst A", initials: "AA" };
const authorB = { name: "Analyst B", initials: "AB" };
const published = {
  kind: "note" as const,
  state: "published" as const,
  id: 11,
  rev: 1,
  author: authorA,
  committedAt: "2026-12-16T09:00:00Z",
  mine: false,
  runAsOf: "2025-06-30",
  runAvailable: true,
  onThisRun: false,
  text: "Spoke to management",
  figuresUnchecked: false,
};
const withdrawn = {
  kind: "note" as const,
  state: "withdrawn" as const,
  id: 12,
  author: authorB,
  committedAt: "2026-12-15T09:00:00Z",
  withdrawnBy: authorB,
  withdrawnAt: "2026-12-16T10:00:00Z",
  reason: "wrong issuer",
  // A withdrawn input must never draw a text, even if the reply carried one.
  text: "Withdrawn secret words",
};
const list: UnmatchedReply = {
  topics: [
    { id: 7, rev: 3, key: "name:Example P", inputs: [published, withdrawn] },
    { id: 8, rev: 5, key: "name:Example G", inputs: [] },
  ],
  issuers: [
    { run: "P0", key: "id:x1", name: "Example P", topic: null },
    { run: "P2", key: "id:xp", name: "Example Q", topic: { id: 21, rev: 4, inputs: 2 } },
    { run: "G1", key: "id:g", name: "Example G2", topic: { id: 22, rev: 9, inputs: 1 } },
    { run: "N1", key: "id:n", name: "Example N", topic: { id: 23, rev: 2, inputs: 0 } },
  ],
};
const emptyList: UnmatchedReply = { topics: [], issuers: list.issuers };
const admin = { account: { id: 1, display_name: "Z", profile_type: "admin" } };
const analyst = { account: { id: 2, display_name: "A", profile_type: "analyst" } };

type Handler = () => Response | Promise<Response>;
function serve(routes: { me?: unknown; unmatched?: Handler[]; assign?: Handler }) {
  const unmatched = [...(routes.unmatched ?? [])];
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
    if (path === "/auth/me") return Promise.resolve(Response.json(routes.me ?? admin));
    if (path === "/connected/iq/unmatched") {
      const next = unmatched.length > 1 ? unmatched.shift() : unmatched[0];
      return Promise.resolve(next ? next() : new Response(null, { status: 404 }));
    }
    if (path === "/connected/iq/unmatched/7/assign" && routes.assign)
      return Promise.resolve(routes.assign());
    return Promise.resolve(new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
const ok = (body: unknown) => () => Response.json(body);
const refuse = (status: number, body: unknown) => () => Response.json(body, { status });

const pathOf = (input: RequestInfo | URL) => (typeof input === "string" ? input : "");
function assignCalls(fetchMock: ReturnType<typeof serve>) {
  return fetchMock.mock.calls.filter(([path]) => pathOf(path).endsWith("/assign"));
}
function bodyOf(call: unknown[]) {
  return JSON.parse((call[1] as { body: string }).body) as unknown;
}

async function pick(topic: string, run: string, reason = "Issuer confirmed") {
  const picker = await screen.findByRole("combobox", { name: `Issuer for ${topic}` });
  fireEvent.change(picker, { target: { value: run } });
  if (reason)
    fireEvent.change(screen.getByLabelText(`Reason for ${topic}`), { target: { value: reason } });
}
const unmatchedCalls = (fetchMock: ReturnType<typeof serve>) =>
  fetchMock.mock.calls.filter(([path]) => path === "/connected/iq/unmatched");
const moveButton = (topic: string) => screen.getByRole("button", { name: `Move ${topic}` });

beforeEach(() => {
  iq.enabled = true;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("UnmatchedInputs list", () => {
  it("draws a table with headers and each topic's key and inputs from the stubbed reply", async () => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    const table = await screen.findByRole("table", { name: "Unmatched analyst inputs" });
    for (const header of ["Topic", "Inputs", "Issuer", "Reason"])
      expect(within(table).getByRole("columnheader", { name: header })).toBeVisible();
    expect(within(table).getByText("name:Example P")).toBeVisible();
    expect(within(table).getByText("name:Example G")).toBeVisible();
    expect(within(table).getByText("Spoke to management")).toBeVisible();
    expect(within(table).getByText("Analyst A")).toBeVisible();
    expect(within(table).getByText("16 December 2026")).toBeVisible();
  });

  it("shows a withdrawn input with author, date, state and reason and never a text (S0-19)", async () => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    const table = await screen.findByRole("table", { name: "Unmatched analyst inputs" });
    const item = within(table).getByText("Withdrawn").closest("li") as HTMLElement;
    expect(within(item).getByText("Analyst B")).toBeVisible();
    expect(within(item).getByText("15 December 2026")).toBeVisible();
    expect(within(item).getByText("wrong issuer")).toBeVisible();
    expect(item).not.toHaveTextContent("Spoke to management");
    expect(item).not.toHaveTextContent("Withdrawn secret words");
    expect(item).toHaveTextContent("Reason: wrong issuer");
  });

  it("labels a note whose figures were not checked (M1)", async () => {
    const flagged = { ...published, id: 31, text: "Leverage is 6.2x", figuresUnchecked: true };
    serve({
      unmatched: [
        ok({ ...list, topics: [{ id: 7, rev: 3, key: "name:Example P", inputs: [flagged] }] }),
      ],
    });
    render(<UnmatchedInputs />);
    const table = await screen.findByRole("table", { name: "Unmatched analyst inputs" });
    const item = within(table).getByText("Leverage is 6.2x").closest("li") as HTMLElement;
    expect(within(item).getByText("figures not checked")).toBeVisible();
    expect(within(table).queryAllByText("figures not checked")).toHaveLength(1);
  });

  it("draws Reviewed for a reviewed input and never figures not checked (L4)", async () => {
    const reviewed = {
      ...published,
      id: 32,
      kind: "reviewed" as const,
      text: "stray words",
      figuresUnchecked: true,
    };
    const noted = { ...published, id: 33, text: "A real note" };
    serve({
      unmatched: [
        ok({
          ...list,
          topics: [{ id: 7, rev: 3, key: "name:Example P", inputs: [reviewed, noted] }],
        }),
      ],
    });
    render(<UnmatchedInputs />);
    const table = await screen.findByRole("table", { name: "Unmatched analyst inputs" });
    expect(within(table).getByText("Reviewed")).toBeVisible();
    expect(within(table).queryByText("stray words")).toBeNull();
    expect(within(table).queryByText("figures not checked")).toBeNull();
    expect(within(table).getByText("A real note")).toBeVisible();
  });

  it("logs a failed account read (L2)", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    render(<UnmatchedInputs />);
    await waitFor(() => {
      expect(error).toHaveBeenCalledWith(
        "The signed-in account could not be read:",
        expect.anything(),
      );
    });
  });

  it("says so when nothing waits to be matched", async () => {
    serve({ unmatched: [ok(emptyList)] });
    render(<UnmatchedInputs />);
    expect(await screen.findByText("No analyst input is waiting to be matched")).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("is not drawn for an analyst and asks nothing", async () => {
    const fetchMock = serve({ me: analyst, unmatched: [ok(list)] });
    const { container } = render(<UnmatchedInputs />);
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith("/auth/me", expect.anything());
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(container).toBeEmptyDOMElement();
    expect(fetchMock.mock.calls.some(([path]) => pathOf(path).includes("unmatched"))).toBe(false);
  });
});

describe("UnmatchedInputs picker (AU-4)", () => {
  it.each([
    ["P2", "has analyst views", "2"],
    ["G1", "has analyst views", "1"],
  ])("reads %s as has analyst views with its count", async (run, words, count) => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    await pick("name:Example P", run, "");
    const label = await screen.findByText(`${words} · ${count}`);
    expect(label).toBeVisible();
    expect(label.textContent).not.toMatch(/[()]/);
  });

  it.each([
    ["P0", "a null topic"],
    ["N1", "a topic with no published input"],
  ])("reads %s (%s) as no analyst view yet", async (run) => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    await pick("name:Example P", run, "");
    expect(await screen.findByText("no analyst view yet")).toBeVisible();
  });
});

describe("UnmatchedInputs Move", () => {
  it("keeps Move disabled and says why when the reason holds a tab", async () => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0", "bad\treason");
    expect(moveButton("name:Example P")).toBeDisabled();
    expect(
      screen.getByText(
        "The reason holds a tab or an invisible character that cannot be saved. Remove it.",
      ),
    ).toBeVisible();
  });

  it("is disabled without a reason and without an issuer", async () => {
    serve({ unmatched: [ok(list)] });
    render(<UnmatchedInputs />);
    await screen.findByRole("table");
    expect(moveButton("name:Example P")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason for name:Example P"), {
      target: { value: "why" },
    });
    expect(moveButton("name:Example P")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason for name:Example P"), {
      target: { value: "  " },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Issuer for name:Example P" }), {
      target: { value: "P0" },
    });
    expect(moveButton("name:Example P")).toBeDisabled();
  });

  it("sends the source rev, the key as targetKey and the topic's id and rev (S0-24)", async () => {
    const fetchMock = serve({
      unmatched: [ok(list), ok(emptyList)],
      assign: ok({ target: 21, rev: 5 }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P2");
    fireEvent.click(moveButton("name:Example P"));
    await screen.findByText("No analyst input is waiting to be matched");
    expect(assignCalls(fetchMock)).toHaveLength(1);
    expect(bodyOf(assignCalls(fetchMock)[0] ?? [])).toEqual({
      run: "P2",
      reason: "Issuer confirmed",
      sourceRev: 3,
      targetKey: "id:xp",
      targetTopicId: 21,
      targetRev: 4,
    });
  });

  it("sends both topic fields null and still the targetKey for an issuer with no topic (S0-13, S0-31)", async () => {
    const fetchMock = serve({
      unmatched: [ok(list), ok(emptyList)],
      assign: ok({ target: 30, rev: 1 }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    await screen.findByText("No analyst input is waiting to be matched");
    expect(bodyOf(assignCalls(fetchMock)[0] ?? [])).toEqual({
      run: "P0",
      reason: "Issuer confirmed",
      sourceRev: 3,
      targetKey: "id:x1",
      targetTopicId: null,
      targetRev: null,
    });
  });

  it("reloads after a move and goes on listing the topics still waiting (S0-17)", async () => {
    const rest: UnmatchedReply = {
      ...list,
      topics: [list.topics[1] as UnmatchedReply["topics"][0]],
    };
    const fetchMock = serve({
      unmatched: [ok(list), ok(rest)],
      assign: ok({ target: 21, rev: 5 }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P2");
    fireEvent.click(moveButton("name:Example P"));
    // Wait for the reload's request, then for the reloaded table: the loading skeleton between
    // the two lists draws no topic, so an absence seen there proves nothing.
    await waitFor(() => {
      expect(unmatchedCalls(fetchMock)).toHaveLength(2);
    });
    const table = await screen.findByRole("table", { name: "Unmatched analyst inputs" });
    expect(within(table).getByText("name:Example G")).toBeVisible();
    expect(within(table).queryByText("name:Example P")).toBeNull();
    expect(unmatchedCalls(fetchMock)).toHaveLength(2);
  });
});

describe("UnmatchedInputs failures by code (PD-24, S0-23)", () => {
  const stale = "This changed elsewhere and has been reloaded";

  it("reloads on revision_conflict, says so, and clears the pick", async () => {
    const fetchMock = serve({
      unmatched: [ok(list), ok(list)],
      assign: refuse(409, {
        error: "revision_conflict",
        message: "stale",
        current: { source: { id: 7, rev: 4 }, target: null },
      }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(await screen.findByText(stale)).toBeVisible();
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.filter(([path]) => path === "/connected/iq/unmatched"),
      ).toHaveLength(2);
    });
    expect(screen.getByRole("combobox", { name: "Issuer for name:Example P" })).toHaveValue("");
  });

  it.each([
    ["source_matched", "This topic already belongs to a current issuer. Nothing was moved"],
    ["library_unavailable", "The library cannot be read right now. Nothing was saved"],
  ])("shows its own sentence for %s and not the stale-write one", async (error, sentence) => {
    serve({ unmatched: [ok(list)], assign: refuse(409, { error, message: "x" }) });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(await screen.findByText(sentence)).toBeVisible();
    expect(screen.queryByText(stale)).toBeNull();
  });

  it.each(["source_matched", "library_unavailable"])(
    "does not reload after %s on Move",
    async (error) => {
      const fetchMock = serve({
        unmatched: [ok(list), ok(list)],
        assign: refuse(409, { error, message: "x" }),
      });
      render(<UnmatchedInputs />);
      await pick("name:Example P", "P0");
      fireEvent.click(moveButton("name:Example P"));
      await screen.findByRole("alert");
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(unmatchedCalls(fetchMock)).toHaveLength(1);
    },
  );

  it("draws the refusal sentence for a 404 on Move and reloads the list", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const fetchMock = serve({
      unmatched: [ok(list), ok(list)],
      assign: refuse(404, { error: "not_found", message: "x" }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(
      await screen.findByText("The move could not be completed. Nothing was moved"),
    ).toBeVisible();
    expect(screen.queryByText(stale)).toBeNull();
    await waitFor(() => {
      expect(unmatchedCalls(fetchMock)).toHaveLength(2);
    });
    expect(console.warn).toHaveBeenCalled();
  });

  const unconfirmed = "The move could not be confirmed. The list has been reloaded";

  it.each([
    ["a network failure", () => Promise.reject(new TypeError("Failed to fetch"))],
    ["a 503", () => new Response(null, { status: 503 })],
    ["a 408", () => new Response(null, { status: 408 })],
    ["a non-JSON 400", () => new Response("bad gateway", { status: 400 })],
    ["a 200 whose body cannot be read", () => new Response("not json", { status: 200 })],
  ])(
    "says the move could not be confirmed and reloads the list after %s",
    async (_name, assign) => {
      vi.spyOn(console, "warn").mockImplementation(() => undefined);
      const fetchMock = serve({ unmatched: [ok(list), ok(list)], assign });
      render(<UnmatchedInputs />);
      await pick("name:Example P", "P0");
      fireEvent.click(moveButton("name:Example P"));
      expect(await screen.findByText(unconfirmed)).toBeVisible();
      await waitFor(() => {
        expect(unmatchedCalls(fetchMock)).toHaveLength(2);
      });
      expect(screen.queryByText(/Nothing was moved/)).toBeNull();
    },
  );

  it.each([
    ["a 409 refusal", 409, { error: "private_case", message: "x" }],
    ["a 400 refusal", 400, { error: "invalid_request", message: "x" }],
  ])("keeps its sentence and does not reload after %s", async (_name, status, body) => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const fetchMock = serve({ unmatched: [ok(list), ok(list)], assign: refuse(status, body) });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(
      await screen.findByText("The move could not be completed. Nothing was moved"),
    ).toBeVisible();
    expect(screen.queryByText(unconfirmed)).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(unmatchedCalls(fetchMock)).toHaveLength(1);
  });

  it.each([
    ["401", 401, { error: "unauthorized", message: "x" }],
    ["403", 403, { error: "forbidden", message: "x" }],
  ])("shows the sign-in sentence and does not reload after %s", async (_name, status, body) => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const fetchMock = serve({ unmatched: [ok(list), ok(list)], assign: refuse(status, body) });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(
      await screen.findByText("Your sign-in may have ended. Sign in again, then try again."),
    ).toBeVisible();
    expect(screen.queryByText(unconfirmed)).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(unmatchedCalls(fetchMock)).toHaveLength(1);
  });

  it("keeps the unconfirmed notice when the post-move reload fails", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    serve({
      unmatched: [ok(list), () => new Response(null, { status: 500 })],
      assign: () => new Response(null, { status: 503 }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    expect(await screen.findByText(unconfirmed)).toBeVisible();
    expect(
      await screen.findByText("The unmatched analyst inputs could not be loaded"),
    ).toBeVisible();
  });

  it("keeps no pick or reason made against an older list once a reload lands (AU-1, S0-31)", async () => {
    let release: (reply: Response) => void = () => undefined;
    const second = new Promise<Response>((resolve) => {
      release = resolve;
    });
    const renamed: UnmatchedReply = {
      ...list,
      issuers: list.issuers.map((issuer) =>
        issuer.run === "P0" ? { ...issuer, key: "id:other" } : issuer,
      ),
    };
    const fetchMock = serve({
      unmatched: [ok(list), () => second, ok(renamed)],
      assign: refuse(409, {
        error: "revision_conflict",
        message: "stale",
        current: { source: { id: 7, rev: 4 }, target: null },
      }),
    });
    render(<UnmatchedInputs />);
    await pick("name:Example P", "P0");
    fireEvent.click(moveButton("name:Example P"));
    await screen.findByText(stale);
    // While the reload is in flight, nothing of the old list can be used.
    expect(screen.queryByRole("combobox", { name: "Issuer for name:Example P" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Move name:Example P" })).toBeNull();
    release(Response.json(renamed));
    const picker = await screen.findByRole("combobox", { name: "Issuer for name:Example P" });
    expect(picker).toHaveValue("");
    expect(screen.getByLabelText("Reason for name:Example P")).toHaveValue("");
    expect(moveButton("name:Example P")).toBeDisabled();
    expect(assignCalls(fetchMock)).toHaveLength(1);
    expect(bodyOf(assignCalls(fetchMock)[0] ?? [])).toMatchObject({ targetKey: "id:x1" });
  });
});

describe("UnmatchedInputs load failure", () => {
  it("draws the failed state with Retry, and Retry asks again", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const fetchMock = serve({
      unmatched: [() => new Response(null, { status: 500 }), ok(list)],
    });
    render(<UnmatchedInputs />);
    expect(
      await screen.findByText("The unmatched analyst inputs could not be loaded"),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByRole("table");
    expect(unmatchedCalls(fetchMock)).toHaveLength(2);
  });

  it("draws the failed state for a first library_unavailable with analyst inputs on", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    serve({ unmatched: [refuse(409, { error: "library_unavailable", message: "x" })] });
    render(<UnmatchedInputs />);
    expect(
      await screen.findByText("The unmatched analyst inputs could not be loaded"),
    ).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("UnmatchedInputs with analyst inputs off (S0-32)", () => {
  beforeEach(() => {
    iq.enabled = false;
  });

  it.each([
    [
      "not_this_build",
      "The analyst inputs store was not made by this build. Analyst inputs are off",
    ],
    [
      "unknown_version",
      "The analyst inputs store has a version this build does not know. Analyst inputs are off",
    ],
    [
      "not_private",
      "The analyst inputs folder or file is open to other users. Analyst inputs are off",
    ],
    ["cannot_open", "The analyst inputs store could not be opened. Analyst inputs are off"],
  ])("draws the sentence for %s and no list", async (reason, sentence) => {
    const fetchMock = serve({
      unmatched: [refuse(409, { error: "iq_unavailable", message: "x", reason })],
    });
    render(<UnmatchedInputs />);
    expect(await screen.findByText(sentence)).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
    expect(
      fetchMock.mock.calls.filter(([path]) => path === "/connected/iq/unmatched"),
    ).toHaveLength(1);
  });

  it.each([
    ["no reason", { error: "iq_unavailable", message: "x" }],
    ["an unknown reason", { error: "iq_unavailable", message: "x", reason: "other" }],
    ["a prototype key", { error: "iq_unavailable", message: "x", reason: "toString" }],
  ])("draws only 'Analyst inputs are off' for %s", async (_name, body) => {
    serve({ unmatched: [refuse(409, body)] });
    render(<UnmatchedInputs />);
    expect(await screen.findByText("Analyst inputs are off")).toBeVisible();
  });

  it("draws nothing for a 404", async () => {
    const fetchMock = serve({ unmatched: [() => new Response(null, { status: 404 })] });
    const { container } = render(<UnmatchedInputs />);
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([path]) => path === "/connected/iq/unmatched")).toBe(true);
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it("draws nothing for an analyst and asks nothing", async () => {
    const fetchMock = serve({
      me: analyst,
      unmatched: [refuse(409, { error: "iq_unavailable", message: "x", reason: "not_this_build" })],
    });
    const { container } = render(<UnmatchedInputs />);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(container).toBeEmptyDOMElement();
    expect(fetchMock.mock.calls.some(([path]) => pathOf(path).includes("unmatched"))).toBe(false);
  });
});
