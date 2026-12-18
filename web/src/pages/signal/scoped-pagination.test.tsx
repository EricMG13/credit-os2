import { act, fireEvent, screen, within } from "@testing-library/react";
import { format2With, lookAgain, serve, showLive } from "./live/test-helpers";

const changes = "GET /connected/signal/run-changes";
const feed = "GET /signal/api/feed?view=foryou&window=1Y";
const cursor = "2026-03-10T12:00:00Z|801";
const scopedTitle = "Scoped ledger update";
const otherTitle = "Other issuer update";
const excerpt = "Retained vendor excerpt.";
const portfolio = {
  key: "clo",
  name: "CLO",
  portfolioScope: "standing",
  runFolder: null,
  asOf: null,
};

function page(title: string, id: number, name: string, summary: string, next: string | null) {
  return Response.json({
    cards: [
      {
        id,
        title,
        link: "",
        source: "Vendor source",
        kind: "vendor_email",
        published_at: "2026-03-10T12:00:00Z",
        other_sources: 0,
        saved: false,
        issuers: [{ id: String(id), name }],
        summary,
      },
    ],
    next_before: next,
    newest: 801,
    total_matching: 2,
    truncated: next !== null,
    lanes_status: { vendor_email: "active" },
  });
}

it("pages through an empty scoped page and refreshes the open story after vendor policy changes", async () => {
  const initial = format2With((snapshot) => {
    snapshot.policyEpoch = 7;
  });
  const server = serve(initial);
  const companion = { portfolios: [portfolio], runChanges: [], covenantQuickFilters: [] };
  server.replies.set(changes, () => Response.json(companion));
  server.replies.set(`${changes}?portfolioScope=standing&portfolioKey=clo`, () =>
    Response.json({ ...companion, scopeIssuerKeys: ["corvane"] }),
  );
  server.replies.set("GET /connected/signal-linked", () =>
    Response.json({ linked: [{ name: "Corvane Packaging", libraryKey: "corvane" }] }),
  );
  server.replies.set(feed, () => page(otherTitle, 801, "Other issuer", "", cursor));
  server.replies.set(`${feed}&before=${encodeURIComponent(cursor)}`, () =>
    page(scopedTitle, 802, "Corvane Packaging", excerpt, null),
  );

  showLive("#/signal/main/feed/for-you");
  fireEvent.click(await screen.findByRole("button", { name: /Scope/ }, { timeout: 10_000 }));
  fireEvent.click(await screen.findByRole("option", { name: "Standing · CLO" }));
  fireEvent.click(screen.getByRole("button", { name: "Split pane" }));
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  const more = await screen.findByRole("button", { name: "Load more" });
  expect(screen.queryByText(otherTitle)).toBeNull();
  expect(screen.queryByText(/2 matching/)).toBeNull();
  fireEvent.click(more);
  const pane = await screen.findByRole("complementary", { name: "Reading pane" });
  expect(within(pane).getByText(excerpt)).toBeVisible();
  expect(screen.getByText("1 matching")).toBeVisible();

  const refreshed = structuredClone(initial);
  refreshed.scenes[0].snapshot.policyEpoch = 8;
  server.snapshot = refreshed;
  let reply: ((value: Response) => void) | undefined;
  server.replies.set(
    feed,
    () =>
      new Promise((resolve) => {
        reply = resolve;
      }),
  );
  await lookAgain();
  expect(screen.queryByText(excerpt)).toBeNull();
  await act(() => Promise.resolve(reply?.(page(scopedTitle, 802, "Corvane Packaging", "", null))));
  const redacted = await screen.findByRole("complementary", { name: "Reading pane" });
  expect(within(redacted).getByRole("heading", { name: scopedTitle })).toBeVisible();
  expect(within(redacted).queryByText(excerpt)).toBeNull();
}, 15_000);
