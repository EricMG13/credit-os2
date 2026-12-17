import assert from "node:assert/strict";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { MotionRoot } from "@/motion/MotionRoot";
import { SignalLive } from "./live/SignalLive";
import { currentWith, lookAgain, refusal, serve, showLive, storyLike } from "./live/test-helpers";
import { page } from "./test-helpers";

const { setReducedMotion } = vi.hoisted(() => {
  let matches = false;
  const query = "(prefers-reduced-motion: reduce)";
  const createMedia = (mediaQuery: string): MediaQueryList =>
    Object.assign(new EventTarget(), {
      media: mediaQuery,
      matches: false,
      onchange: null,
      addListener() {},
      removeListener() {},
    });
  const media = createMedia(query);
  Object.defineProperty(media, "matches", { get: () => matches });
  globalThis.matchMedia = (requested: string) =>
    requested === query ? media : createMedia(requested);
  return {
    setReducedMotion: (next: boolean) => {
      matches = next;
      media.dispatchEvent(Object.assign(new Event("change"), { matches, media: query }));
    },
  };
});

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
  setReducedMotion(false);
});

const existing = { id: 1, title: "Corvane Packaging to close two plants as volumes fall" };
const first = { id: 901, title: "Newly checked credit news" };
const second = { id: 902, title: "Story outside the one-year window" };
const older = { id: 900, title: "Earlier refinancing" };
type CardSpec = { id: number; title: string };

const markedHeadlines = () =>
  page()
    .getAllByRole("article")
    .filter((article) => article.querySelector('[data-motion="mark"]'))
    .map((article) => within(article).getByRole("heading", { level: 2 }).textContent);

function clickButton(button: HTMLElement) {
  act(() => {
    button.focus();
    fireEvent.click(button);
  });
}

function cardsResponse(
  cards: CardSpec[],
  total = cards.length,
  next: string | null = null,
  saved = false,
) {
  return Response.json({
    cards: cards.map((card) => ({ ...card, saved, kind: "news", source: "Wire" })),
    next_before: next,
    total_matching: total,
    truncated: next !== null,
    lanes_status: { archive: "searched" },
  });
}

function buildSnapshot(view: "latest" | "saved", extras: CardSpec[] = [], keepExisting = true) {
  return currentWith((snapshot) => {
    const { feed, channels } = snapshot;
    const ids = keepExisting ? ["1"] : [];
    if (view === "saved") {
      for (const story of feed.stories) story.saved = keepExisting && story.id === "1";
    }
    feed.views[view].top = [...ids];
    feed.views[view].latest = [...ids];
    for (const item of extras) {
      const id = String(item.id);
      feed.stories.unshift({ ...storyLike(id, item.title), saved: view === "saved" });
      feed.views[view].top.unshift(id);
      feed.views[view].latest.unshift(id);
    }
    if (view === "saved") channels.savedCount = String(feed.views.saved.top.length);
  });
}

async function openFiltered(
  view: "latest" | "saved",
  initialCards: CardSpec[],
  next: string | null = null,
) {
  const route = `GET /signal/api/feed?view=${view}&window=1Y`;
  const saved = view === "saved";
  const server = serve(buildSnapshot(view));
  server.replies.set("GET /connected/signal-linked", () => Response.json({ linked: [] }));
  server.replies.set(route, () =>
    cardsResponse(initialCards, initialCards.length + (next ? 1 : 0), next, saved),
  );
  showLive(`#/signal/main/feed/${view}`);
  await screen.findByRole("heading", { name: existing.title, level: 2 });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  await screen.findByText(/matching/);
  return { server, route };
}

async function revealFirstAndClear(
  server: ReturnType<typeof serve>,
  route: string,
  view: "latest" | "saved",
) {
  server.snapshot = buildSnapshot(view, [first]);
  await lookAgain();
  server.replies.set(route, () => cardsResponse([existing, first], 2, null, view === "saved"));
  clickButton(await screen.findByRole("button", { name: "Show 1 new story" }));
  await screen.findByRole("heading", { name: first.title, level: 2 });
  expect(markedHeadlines()).toEqual([first.title]);
  await waitFor(
    () => {
      expect(markedHeadlines()).toEqual([]);
    },
    { timeout: 3000 },
  );
}

function triggerUnsave(server: ReturnType<typeof serve>, remaining: CardSpec[]) {
  server.replies.set("DELETE /signal/api/stories/1/save", () => {
    server.snapshot = buildSnapshot("saved", remaining, false);
    return Response.json({});
  });
  const card = screen.getByRole("heading", { name: existing.title, level: 2 }).closest("article");
  assert.ok(card);
  clickButton(within(card).getByRole("button", { name: /^Saved:/ }));
}

it("M1a: second Show that reveals nothing into the server window marks nothing", async () => {
  const { server, route } = await openFiltered("latest", [existing]);
  await revealFirstAndClear(server, route, "latest");

  server.snapshot = buildSnapshot("latest", [first, second]);
  await lookAgain();
  const again = await screen.findByRole("button", { name: "Show 1 new story" });
  clickButton(again);
  await waitFor(() => {
    expect(again).not.toBeInTheDocument();
  });
  await screen.findByRole("heading", { name: first.title, level: 2 });
  expect(screen.queryByRole("heading", { name: second.title, level: 2 })).toBeNull();
  expect(markedHeadlines()).toEqual([]);
});

it("M1b: unsave reload in filtered Saved clears prior reveal marks", async () => {
  const { server, route } = await openFiltered("saved", [existing]);
  await revealFirstAndClear(server, route, "saved");

  server.replies.set(route, () => cardsResponse([first], 1, null, true));
  triggerUnsave(server, [first]);
  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: existing.title, level: 2 })).toBeNull();
  });
  await screen.findByRole("heading", { name: first.title, level: 2 });
  expect(markedHeadlines()).toEqual([]);
});

it("M1c: Retry after failed non-reveal reload marks nothing, while Retry of failed Show marks revealed", async () => {
  const { server, route } = await openFiltered("saved", [existing]);
  await revealFirstAndClear(server, route, "saved");

  server.replies.set(route, refusal(503, "Please try again"));
  triggerUnsave(server, [first]);
  const retry = await screen.findByRole("button", { name: "Retry" });
  server.replies.set(route, () => cardsResponse([first], 1, null, true));
  clickButton(retry);
  await screen.findByRole("heading", { name: first.title, level: 2 });
  expect(markedHeadlines()).toEqual([]);

  cleanup();
  const latest = await openFiltered("latest", [existing]);
  latest.server.snapshot = buildSnapshot("latest", [first]);
  await lookAgain();
  latest.server.replies.set(latest.route, refusal(503, "Please try again"));
  clickButton(await screen.findByRole("button", { name: "Show 1 new story" }));
  const showRetry = await screen.findByRole("button", { name: "Retry" });
  latest.server.replies.set(latest.route, () => cardsResponse([existing, first]));
  clickButton(showRetry);
  await screen.findByRole("heading", { name: first.title, level: 2 });
  expect(markedHeadlines()).toEqual([first.title]);
});

it("M1d: unsave reload after Load more clears stale more arrival so remounted cards do not start at opacity 0", async () => {
  const cursor = "2026-12-01T12:00:00+00:00|1";
  const { server, route } = await openFiltered("saved", [existing], cursor);
  server.replies.set(`${route}&${new URLSearchParams({ before: cursor }).toString()}`, () =>
    cardsResponse([older], 2, null, true),
  );
  clickButton(await screen.findByRole("button", { name: "Load more" }));
  await screen.findByRole("heading", { name: older.title, level: 2 });

  MotionGlobalConfig.skipAnimations = false;
  server.replies.set(route, () => cardsResponse([older], 1, null, true));
  triggerUnsave(server, [older]);
  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: existing.title, level: 2 })).toBeNull();
  });
  const heading = await screen.findByRole("heading", { name: older.title, level: 2 });
  const card = heading.closest("article");
  assert.ok(card);
  expect(getComputedStyle(card).opacity).toBe("1");
});

it("L3: mid-session reduced-motion toggle keeps the waiting pill button mounted and focused, and clicking dismisses it synchronously", async () => {
  MotionGlobalConfig.skipAnimations = false;
  const server = serve(buildSnapshot("latest"));
  server.replies.set("GET /connected/signal-linked", () => Response.json({ linked: [] }));
  window.location.hash = "#/signal/main/feed/latest";
  render(
    <MotionRoot>
      <SignalLive />
    </MotionRoot>,
  );
  await screen.findByRole("heading", { name: existing.title, level: 2 });

  server.snapshot = buildSnapshot("latest", [first]);
  await lookAgain();
  const pillButton = await screen.findByRole("button", { name: "Show 1 new story" });
  act(() => {
    pillButton.focus();
  });
  expect(pillButton).toHaveFocus();

  act(() => {
    setReducedMotion(true);
  });
  await lookAgain();
  const afterToggle = screen.getByRole("button", { name: "Show 1 new story" });
  expect(afterToggle).toBe(pillButton);
  expect(afterToggle).toHaveFocus();

  act(() => {
    fireEvent.click(afterToggle);
  });
  expect(screen.queryByRole("button", { name: "Show 1 new story" })).toBeNull();
});
