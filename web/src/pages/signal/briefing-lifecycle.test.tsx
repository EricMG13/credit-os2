import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { currentWith, refusal, serve, showLive } from "./live/test-helpers";

const LIST = "GET /signal/api/briefings";
const DETAIL = "GET /signal/api/briefings/21";
const record = {
  id: "21",
  owner: "Mara L",
  owned_by_viewer: true,
  name: "Desk Market Brief",
  mode: "pulse",
  visibility: "private",
  scope_kind: "desk_all",
  scope_ref: "",
  window_preset: "1M",
  date_from: null,
  date_to: null,
  topic_query: "",
  markets: [],
  allow_web_search: false,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};
const listed = () => Response.json({ briefings: [record] });
const empty = () => Response.json({ briefings: [] });
const details = () => Response.json({ ...record, runs: [] });
const saved = () => within(screen.getByRole("region", { name: "Saved briefings" }));
const panel = () => within(screen.getByRole("region", { name: "Briefing run details" }));

it.each([
  ["queued", "Queued", /queued for execution/iu],
  ["claimed", "Running", /(?:is running|in progress)/iu],
] as const)("U21-06 matches the %s run badge and its explanation", async (status, label, copy) => {
  const server = serve(currentWith());
  server.replies.set(LIST, listed);
  server.replies.set(DETAIL, () =>
    Response.json({
      ...record,
      runs: [
        {
          id: "201",
          briefing_id: record.id,
          triggered_by: "Mara L",
          status,
          created_at: "2026-12-05T10:01:00Z",
          finished_at: null,
          error_code: null,
          withheld: false,
          result: null,
        },
      ],
    }),
  );
  showLive("#/signal/main/briefings");
  await screen.findByRole("heading", { name: record.name });
  const active = panel();
  expect(await active.findByText(label, { exact: true })).toBeVisible();
  expect(active.getByText(copy)).toBeVisible();
  if (status === "claimed") expect(active.queryByText(/queued for execution/iu)).toBeNull();
  expect(active.getByRole("button", { name: /^Refresh$/u })).toBeEnabled();
  expect(active.queryByText("Nothing material")).toBeNull();
});

async function showRun(status: string, error_code: string | null, result: unknown) {
  const server = serve(currentWith());
  server.replies.set(LIST, listed);
  server.replies.set(DETAIL, () =>
    Response.json({
      ...record,
      runs: [
        {
          id: "202",
          briefing_id: record.id,
          triggered_by: "Mara L",
          status,
          created_at: "2026-12-05T10:01:00Z",
          finished_at: "2026-12-05T10:03:00Z",
          error_code,
          withheld: false,
          result,
        },
      ],
    }),
  );
  showLive("#/signal/main/briefings");
  await screen.findByRole("heading", { name: record.name });
  return panel();
}

it("U21-06 reads a completed run headline, summary, then source lanes, then cited stories", async () => {
  const active = await showRun("completed", null, {
    headline: "Refinancing window reopens for single-B issuers",
    executive_summary: "Spreads tightened across the desk's names.",
    lanes_status: { archive: "searched", vendor_email: "empty" },
    citations: [{ id: 1, title: "Harbour Wire story", source: "Harbour Wire" }],
  });
  const headline = await active.findByRole("heading", {
    name: "Refinancing window reopens for single-B issuers",
  });
  const summary = active.getByText("Spreads tightened across the desk's names.");
  const lanes = active.getByLabelText("Briefing lanes");
  const cited = active.getByRole("heading", { name: "Cited stories" });
  const follows = (first: Element, second: Element) =>
    Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(follows(headline, summary)).toBe(true);
  expect(follows(summary, lanes)).toBe(true);
  expect(follows(lanes, cited)).toBe(true);
});

it("U21-06 leads a failed run with a readable next action before its error code", async () => {
  const active = await showRun("failed_model", "model_timeout", null);
  const alert = await active.findByRole("alert");
  const text = alert.textContent ?? "";
  const action = text.search(/try again|run (?:the briefing |it )?again|retry/iu);
  const code = text.indexOf("model_timeout");
  expect(action).toBeGreaterThanOrEqual(0);
  expect(code).toBeGreaterThan(action);
  expect(text).not.toMatch(/^Briefing run failed \(/u);
});

it("clears the selected details when a successful refresh reports an empty list", async () => {
  const server = serve(currentWith());
  server.replies.set(LIST, listed);
  server.replies.set(DETAIL, details);
  showLive("#/signal/main/briefings");
  await screen.findByRole("heading", { name: record.name });

  server.replies.set(LIST, empty);
  fireEvent.click(saved().getByRole("button", { name: "Refresh" }));
  await screen.findByText(/No briefings yet/);

  expect(panel().queryByRole("heading", { name: record.name })).not.toBeInTheDocument();
  expect(panel().queryByRole("button", { name: "Run briefing" })).not.toBeInTheDocument();
});

it("keeps a successful create in the saved list when an older list reply arrives late", async () => {
  const server = serve(currentWith());
  let finishList!: (response: Response) => void;
  const initial = new Promise<Response>((resolve) => {
    finishList = resolve;
  });
  let listReads = 0;
  server.replies.set(LIST, () => {
    listReads++;
    return listReads === 1 ? initial : listed();
  });
  server.replies.set("POST /signal/api/briefings", () => Response.json(record));
  server.replies.set(DETAIL, details);
  showLive("#/signal/main/briefings");
  await screen.findByText("Loading briefings...");

  fireEvent.change(screen.getByRole("textbox", { name: /Briefing name/ }), {
    target: { value: record.name },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create briefing" }));
  await panel().findByRole("heading", { name: record.name });

  await act(async () => {
    finishList(empty());
    await initial;
  });

  await waitFor(() => {
    expect(saved().getByRole("button", { name: /Desk Market Brief/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

it("can retry the only briefing selection after a temporary detail read failure", async () => {
  const server = serve(currentWith());
  server.replies.set(LIST, listed);
  server.replies.set(DETAIL, refusal(503, "Briefing details are temporarily unavailable."));
  showLive("#/signal/main/briefings");
  await screen.findByText("Briefing details are temporarily unavailable.");

  server.replies.set(DETAIL, details);
  const retry = panel().queryByRole("button", { name: /Retry|Refresh/ });
  fireEvent.click(retry ?? saved().getByRole("button", { name: /Desk Market Brief/ }));

  const heading = await panel().findByRole("heading", { name: record.name });
  expect(heading).toBeVisible();
});

const modeName = /^Briefing mode(?: in form)?$/u;

it("U21 Briefings has one composer mode control and no Run action with an empty list", async () => {
  const server = serve(currentWith());
  server.replies.set(LIST, empty);
  showLive("#/signal/main/briefings");
  await screen.findByText(/No briefings yet/u);

  const composer = within(screen.getByRole("region", { name: "Create briefing" }));
  const switches = screen.getAllByRole("group", { name: modeName });
  expect(switches).toHaveLength(1);
  expect(switches[0]).toBe(composer.getByRole("group", { name: modeName }));
  expect(composer.getByRole("button", { name: /^Pulse$/u })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.queryByRole("button", { name: /^Run briefing$/u })).toBeNull();
});

it("U21 Briefings associates the selected saved definition with its Run action", async () => {
  const focused = {
    ...record,
    id: "22",
    name: "Refinancing Research",
    mode: "focused",
    window_preset: "custom",
    date_from: "2026-11-01",
    date_to: "2026-11-30",
    topic_query: "How has refinancing changed?",
    markets: ["Leveraged Loans"],
    allow_web_search: true,
  };
  const server = serve(currentWith());
  server.replies.set(LIST, () => Response.json({ briefings: [record, focused] }));
  server.replies.set(DETAIL, details);
  server.replies.set("GET /signal/api/briefings/22", () => Response.json({ ...focused, runs: [] }));
  const runRequest = "POST /signal/api/briefings/22/run";
  server.replies.set(runRequest, () =>
    Response.json({
      id: "201",
      briefing_id: "22",
      triggered_by: "Mara L",
      status: "queued",
      created_at: "2026-12-05T10:01:00Z",
      finished_at: null,
      error_code: null,
      withheld: false,
      result: null,
    }),
  );
  showLive("#/signal/main/briefings");
  await within(await screen.findByRole("region", { name: "Briefing run details" })).findByRole(
    "heading",
    { name: /^Desk Market Brief$/u },
  );
  const choice = saved().getByRole("button", { name: /^Refinancing Research/u });
  expect(within(choice).getByText("Refinancing Research", { exact: true })).toBeVisible();
  fireEvent.click(choice);

  const result = screen.getByRole("region", { name: "Briefing run details" });
  const active = within(result);
  await active.findByRole("heading", { name: /^Refinancing Research$/u });
  expect(choice).toHaveAttribute("aria-pressed", "true");
  const composer = within(screen.getByRole("region", { name: "Create briefing" }));
  expect(composer.getByRole("button", { name: /^Pulse$/u })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect.soft(screen.getAllByRole("group", { name: modeName })).toHaveLength(1);
  const run = active.getByRole("button", { name: /^Run briefing$/u });
  expect(run).toBeEnabled();
  expect(result).toHaveTextContent(/Focused Research\b.*\bDesk all/u);
  expect.soft(active.queryByText(/How has refinancing changed\?/u)).toBeVisible();
  expect.soft(active.queryByText(/\bLeveraged Loans\b/u)).toBeVisible();
  expect
    .soft(result)
    .toHaveTextContent(
      /(?:2026-11-01|1 Nov(?:ember)? 2026|Nov(?:ember)? 1,? 2026).*?(?:2026-11-30|30 Nov(?:ember)? 2026|Nov(?:ember)? 30,? 2026)|1\s*[–-]\s*30 Nov(?:ember)? 2026|Nov(?:ember)? 1\s*[–-]\s*30,? 2026/u,
    );
  const searchLabel = active.queryByText(/^Public (?:web )?(?:search|sources)$/iu);
  expect.soft(searchLabel).toBeVisible();
  expect.soft(searchLabel?.nextElementSibling).toHaveTextContent(/^(?:on|included|enabled|yes)$/iu);

  fireEvent.click(run);
  expect(await active.findByText("Queued", { exact: true })).toBeVisible();
  expect(server.calls.filter((call) => call.startsWith("POST /signal/api/briefings"))).toEqual([
    runRequest,
  ]);
  expect(server.bodies).toEqual([]);
});
