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
