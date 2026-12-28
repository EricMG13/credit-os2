import { screen, within } from "@testing-library/react";
import { currentWith, serve, showLive } from "./live/test-helpers";

// SIGNAL-Q-013: a queued run waits for the AI pass; say so when AI is not on.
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
const run = {
  id: "1",
  briefing_id: "21",
  triggered_by: "Mara L",
  status: "queued",
  created_at: "2026-12-05T10:01:00Z",
  finished_at: null,
  error_code: null,
  withheld: false,
  result: null,
};

async function open(state: "on" | "off" | "capped") {
  const server = serve(
    currentWith((s) => {
      s.settings.ai.state = state;
      if (state === "on") {
        s.settings.ai.notice = null;
        for (const digest of s.channels.digests) digest.paused = false;
        for (const digest of s.digests) digest.paused = null;
      } else
        s.settings.ai.notice ??= { title: "AI is not running", text: "The AI pass is paused." };
    }),
  );
  server.replies.set("GET /signal/api/briefings", () => Response.json({ briefings: [record] }));
  server.replies.set("GET /signal/api/briefings/21", () =>
    Response.json({ ...record, runs: [run] }),
  );
  showLive("#/signal/main/briefings");
  await screen.findByRole("heading", { name: record.name });
  return within(screen.getByRole("region", { name: "Briefing run details" }));
}

it.each(["off", "capped"] as const)(
  "says a queued run waits for the AI pass when AI is %s",
  async (state) => {
    const panel = await open(state);
    expect(await panel.findByText(/queued for execution/iu)).toBeVisible();
    expect(panel.getByText(/waits until the AI pass is on/iu)).toBeVisible();
  },
);

it("adds no waiting note when AI is on", async () => {
  const panel = await open("on");
  expect(await panel.findByText(/queued for execution/iu)).toBeVisible();
  expect(panel.queryByText(/AI pass/iu)).toBeNull();
});
