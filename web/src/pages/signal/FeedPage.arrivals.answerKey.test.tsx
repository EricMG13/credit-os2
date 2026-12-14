import assert from "node:assert/strict";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { arrival, currentWith, lookAgain, serve, showLive } from "./live/test-helpers";
import { page, show, withMain, type Json } from "./test-helpers";

const feedRoute = "/signal/main/feed/for-you";
const latestRoute = "#/signal/main/feed/latest";
const filteredRoute = "GET /signal/api/feed?view=latest&window=1Y";
const corvane = "Corvane Packaging to close two plants as volumes fall";
const tessaly = "Competition authority opens in-depth review of Tessaly Telecom's tower sale";
const brightwell = "Brightwell Foods extends its term loan by three years";
const oakhaven = "Notice of initial review: Oakhaven Lines and Pellant Terminals";
const digestId = "week-13-nov-card";
const digestTitle = "Leveraged credit: the week to 13 November";

const heading = (name: string) => screen.getByRole("heading", { name, level: 2, exact: true });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name, exact: true }));
function activate(button: HTMLElement) {
  act(() => {
    button.focus();
    fireEvent.click(button);
  });
}
const headline = (article: HTMLElement) => within(article).getByRole("heading", { level: 2 });
const marked = (articles: HTMLElement[]) =>
  articles
    .filter((article) => article.querySelector('[data-motion="mark"]'))
    .map((article) => headline(article).textContent);

function expectList(expected: string[]) {
  const articles = page().getAllByRole("article");
  const list = articles[0]?.parentElement;
  assert.ok(list, "entries have a list parent");
  expect(list.tagName).toBe("DIV");
  expect(list).toHaveClass("divide-y", "divide-border-hairline");
  expect(Array.from(list.children)).toEqual(articles);
  expect(articles.map((article) => article.tagName)).toEqual(expected.map(() => "ARTICLE"));
  expect(articles.map((article) => headline(article).textContent)).toEqual(expected);
  return articles;
}

function digestArrival() {
  return withMain(({ snapshot }) => {
    const feed = snapshot.feed as unknown as Record<string, Json>;
    const view = snapshot.feed.views["for-you"] as unknown as Record<string, Json>;
    feed["digests"] = [
      {
        id: digestId,
        digestId: "weekly-brief",
        issueId: "week-13-nov",
        digestName: "Weekly brief",
        monogram: "WB",
        title: digestTitle,
        date: "Fri 13 Nov",
        unread: false,
        ai: true,
        points: [{ number: "1", lead: "Credit spreads widened over the week" }],
        summary: null,
        nothing: null,
      },
    ];
    view["top"] = ["corvane", "tessaly", "brightwell"];
    view["latest"] = ["tessaly", "brightwell", "corvane"];
    view["shown"] = 2;
    view["waiting"] = { label: "2 new stories", ids: ["oakhaven", digestId] };
    view["older"] = [];
  });
}

it("reveals only the waiting story and digest, keeping the same list and announcing the same pill", async () => {
  show(feedRoute, digestArrival());
  const before = expectList([corvane, tessaly]);
  expect(marked(before)).toEqual([]);
  const showButton = screen.getByRole("button", { name: "Show 2 new stories", exact: true });
  const liveRegion = showButton.closest('[aria-live="polite"]');
  assert.ok(liveRegion, "the waiting pill is announced by its own live region");
  expect(
    within(liveRegion as HTMLElement).getByText("2 new stories", { exact: true }),
  ).toBeVisible();
  activate(showButton);

  expect(heading(oakhaven)).toHaveFocus();
  expect(showButton).not.toBeInTheDocument();
  expect(liveRegion).toBeInTheDocument();
  expect(liveRegion).toHaveAttribute("aria-live", "polite");
  expect(liveRegion).not.toHaveTextContent("2 new stories");
  const after = expectList([oakhaven, digestTitle, corvane, tessaly]);
  before.forEach((card, index) => {
    expect(after[index + 2]).toBe(card);
  });
  const article = after[0];
  assert.ok(article);
  expect(article.firstElementChild).toBe(article.querySelector(":scope > div:first-child"));
  expect(article.querySelector(":scope > div:first-child > span[aria-hidden]")).not.toBeNull();
  expect(article.firstElementChild).toContainElement(heading(oakhaven));
  expect(marked(after)).toEqual([oakhaven, digestTitle]);
  await waitFor(() => {
    expect(marked(after)).toEqual([]);
  });
});

it("does not mark cards entering after a kind filter, search, order change or older reveal", () => {
  show(feedRoute, digestArrival());
  fireEvent.click(screen.getByRole("tab", { name: "News" }));
  expect(marked(expectList([corvane, brightwell]))).toEqual([]);
  fireEvent.click(screen.getByRole("tab", { name: "All" }));
  expect(marked(expectList([corvane, tessaly]))).toEqual([]);
  const search = screen.getByRole("textbox", { name: "Search stories" });
  fireEvent.change(search, { target: { value: "Brightwell" } });
  expect(marked(expectList([brightwell]))).toEqual([]);
  fireEvent.change(search, { target: { value: "" } });
  fireEvent.click(screen.getByRole("radio", { name: "Latest" }));
  const before = expectList([tessaly, brightwell]);
  expect(marked(before)).toEqual([]);

  const older = screen.getByRole("button", { name: "Show older" });
  activate(older);
  const after = expectList([tessaly, brightwell, corvane]);
  before.forEach((card, index) => {
    expect(after[index]).toBe(card);
  });
  expect(marked(after)).toEqual([]);
  expect(heading(corvane)).toHaveFocus();
  expect(older).not.toBeInTheDocument();
});

const liveInitial = () =>
  currentWith(({ feed }) => {
    feed.views.latest.top = ["1"];
    feed.views.latest.latest = ["1"];
  });

function liveServer() {
  const server = serve(liveInitial());
  server.replies.set("GET /connected/signal-linked", () => Response.json({ linked: [] }));
  return server;
}

function filteredPage(
  cards: { id: number; title: string }[],
  total = cards.length,
  next: string | null = null,
) {
  return Response.json({
    cards: cards.map((card) => ({ ...card, kind: "news", source: "Wire" })),
    next_before: next,
    total_matching: total,
    truncated: next !== null,
    lanes_status: { archive: "searched" },
  });
}

it.each([false, true])(
  "marks only the waiting story when live Show uses a server window: %s",
  async (filtered) => {
    const server = liveServer();
    const existing = { id: 1, title: corvane };
    const arriving = { id: 901, title: "Newly checked credit news" };
    const archive = { id: 900, title: "Archive story first returned on refresh" };
    server.replies.set(filteredRoute, () => filteredPage([existing]));
    showLive(latestRoute);
    await screen.findByRole("heading", { name: corvane, level: 2 });
    if (filtered) {
      press("1Y");
      await screen.findByText("1 matching");
    }
    expect(marked(expectList([corvane]))).toEqual([]);

    const latest = liveInitial();
    const scene = latest.scenes[0];
    assert.ok(scene);
    arrival(String(arriving.id), arriving.title)(scene.snapshot);
    server.snapshot = latest;
    await lookAgain();
    const button = await screen.findByRole("button", { name: "Show 1 new story" });
    const region = button.closest('[aria-live="polite"]');
    assert.ok(region, "the live waiting pill uses the mounted announcer");
    expect(marked(expectList([corvane]))).toEqual([]);
    server.replies.set(filteredRoute, () => filteredPage([existing, arriving, archive]));
    activate(button);

    await screen.findByRole("heading", { name: arriving.title, level: 2 });
    await waitFor(() => {
      expect(button).not.toBeInTheDocument();
    });
    expect(region).toBeInTheDocument();
    expect(heading(arriving.title)).toHaveFocus();
    const after = expectList(
      filtered ? [corvane, arriving.title, archive.title] : [arriving.title, corvane],
    );
    expect(marked(after)).toEqual([arriving.title]);
  },
);

it("appends each filtered page in response order with no marks and preserves the current focus behavior", async () => {
  const server = liveServer();
  const cursor = "2026-12-01T12:00:00+00:00|901";
  const next = "2026-12-01T11:00:00+00:00|900";
  const request = (before: string) =>
    filteredRoute + "&" + new URLSearchParams({ before }).toString();
  const retained = { id: 1, title: corvane };
  const older = { id: 900, title: "Earlier refinancing" };
  const oldest = { id: 899, title: "First debt offering" };
  server.replies.set(filteredRoute, () => filteredPage([retained], 3, cursor));
  server.replies.set(request(cursor), () => filteredPage([retained, older], 3, next));
  server.replies.set(request(next), () => filteredPage([oldest], 3));
  showLive(latestRoute);
  await screen.findByRole("heading", { name: corvane, level: 2 });
  press("1Y");
  const button = await screen.findByRole("button", { name: "Load more" });
  activate(button);
  await screen.findByRole("heading", { name: older.title, level: 2 });
  expect(marked(expectList([corvane, older.title]))).toEqual([]);
  expect(button).toHaveFocus();
  fireEvent.click(button);
  await screen.findByRole("heading", { name: oldest.title, level: 2 });
  expect(marked(expectList([corvane, older.title, oldest.title]))).toEqual([]);
  expect(button).not.toBeInTheDocument();
  expect(document.body).toHaveFocus();
  expect(server.calls).toContain(request(cursor));
  expect(server.calls).toContain(request(next));
});
