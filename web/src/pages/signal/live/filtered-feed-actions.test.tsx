import { act, fireEvent, screen, within } from "@testing-library/react";
import { arrival, currentWith, lookAgain, refusal, serve, showLive, unsaved } from "./test-helpers";

function card(
  id: string | number,
  title: string,
  saved = false,
  publishedAt = "2026-12-01T12:00:00Z",
) {
  return {
    id,
    title,
    saved,
    link: "",
    source: "Wire",
    kind: "news",
    summary: "",
    published_at: publishedAt,
    other_sources: 0,
    topics: [],
  };
}

function page(
  cards: Array<ReturnType<typeof card>>,
  total = cards.length,
  before: string | null = null,
) {
  return Response.json({
    cards,
    next_before: before,
    newest: 901,
    total_matching: total,
    truncated: before !== null,
    lanes_status: { archive: "searched", vendor_email: "empty" },
  });
}

it("retry repeats the failed filtered request and draws its recovered stories", async () => {
  const server = serve(currentWith());
  const request = "GET /signal/api/feed?view=latest&window=1Y";
  server.replies.set(request, refusal(503, "Please try again"));
  showLive("#/signal/main/feed/latest");
  await screen.findByRole("heading", { level: 1, name: "Latest" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  const retry = await screen.findByRole("button", { name: "Retry" });
  server.replies.set(request, () => page([card(900, "Recovered filtered story")]));
  await act(() => Promise.resolve(fireEvent.click(retry)));
  expect(server.calls.filter((call: string) => call === request)).toHaveLength(2);
  expect(screen.queryByRole("heading", { name: "Recovered filtered story" })).not.toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("unsaving from filtered Saved removes the story and updates the matching count", async () => {
  const initial = currentWith();
  const snapshot = initial.scenes[0].snapshot;
  const id = snapshot.feed.views.saved.latest[0];
  const story = snapshot.feed.stories.find((story) => story.id === id);
  if (id === undefined || !story?.saved) throw new Error("current sample needs a saved story");
  const { headline } = story;
  const route = "GET /signal/api/feed?view=saved&window=1Y";
  const method = `DELETE /signal/api/stories/${id}/save`;
  const server = serve(initial);
  let saved = true;
  server.replies.set(route, () => page(saved ? [card(id, headline, true)] : []));
  server.replies.set(method, () => {
    saved = false;
    server.snapshot = currentWith(unsaved);
    return Response.json({});
  });
  showLive("#/signal/main/feed/saved");
  await screen.findByRole("heading", { level: 1, name: "Saved" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  const row = (await screen.findByRole("heading", { level: 2, name: headline })).closest("article");
  if (!row) throw new Error("expected a rendered story");
  const button = within(row).getByRole("button", { name: /^Saved:/ });
  expect(screen.getByText("1 matching")).toBeVisible();
  await act(() => Promise.resolve(fireEvent.click(button)));
  expect(server.calls).toContain(method);
  expect(screen.queryByRole("heading", { level: 2, name: headline })).toBeNull();
  expect(screen.queryByText("0 matching")).not.toBeNull();
});

it("Show reveals a matching new story while the live window remains selected", async () => {
  const initial = currentWith();
  const current = initial.scenes[0].snapshot;
  const old = current.feed.stories.find(
    (story) => story.id === current.feed.views.latest.latest[0],
  );
  if (!old) throw new Error("current sample needs a Latest story");
  const headline = "A new matching credit story";
  const next = arrival("901", headline);
  const server = serve(initial);
  const request = "GET /signal/api/feed?view=latest&window=1Y";
  let arrived = false;
  server.replies.set(request, () =>
    page([...(arrived ? [card(901, headline)] : []), card(old.id, old.headline)]),
  );
  showLive("#/signal/main/feed/latest");
  await screen.findByRole("heading", { level: 1, name: "Latest" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  await screen.findByRole("heading", { level: 2, name: old.headline });
  arrived = true;
  server.snapshot = currentWith(next);
  await lookAgain();
  const show = await screen.findByRole("button", { name: "Show 1 new story" });
  await act(() => Promise.resolve(fireEvent.click(show)));
  expect(screen.queryByRole("heading", { level: 2, name: headline })).not.toBeNull();
  expect(screen.getByRole("heading", { level: 2, name: headline })).toHaveFocus();
  expect(screen.getByRole("combobox", { name: "Time window" })).toHaveDisplayValue("1Y");
});

it("revealing one new filtered story keeps a previously loaded older page", async () => {
  const server = serve(currentWith());
  const query = "GET /signal/api/feed?view=latest&window=1Y";
  const cursor = "2026-12-01T12:00:00+00:00|901";
  const revisedCursor = "2026-12-01T12:00:00+00:00|902";
  const recent = Array.from({ length: 30 }, (_, index) =>
    card(930 - index, `Credit news report ${String(index + 1)}`),
  );
  const shifted = recent[29];
  if (!shifted) throw new Error("first page needs 30 stories");
  const earlier = card(900, "Older refinancing story already loaded");
  const next = card(931, "Recently published market story");
  let arrived = false;
  server.replies.set(query, () =>
    arrived ? page([next, ...recent.slice(0, 29)], 32, revisedCursor) : page(recent, 31, cursor),
  );
  server.replies.set(query + "&" + new URLSearchParams({ before: cursor }).toString(), () =>
    page([earlier], arrived ? 32 : 31, null),
  );
  server.replies.set(query + "&" + new URLSearchParams({ before: revisedCursor }).toString(), () =>
    page([shifted, earlier], 32, null),
  );
  showLive("#/signal/main/feed/latest");
  await screen.findByRole("heading", { level: 1, name: "Latest" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  const more = await screen.findByRole("button", { name: "Load more" });
  fireEvent.click(more);
  await screen.findByRole("heading", { name: earlier.title });
  arrived = true;
  server.snapshot = currentWith(arrival(String(next.id), next.title));
  await lookAgain();
  const show = await screen.findByRole("button", { name: "Show 1 new story" });
  await act(() => Promise.resolve(fireEvent.click(show)));
  const revealed = await screen.findByRole("heading", { name: next.title });
  expect(revealed).toHaveFocus();
  expect(screen.queryByRole("heading", { name: earlier.title })).not.toBeNull();
});

it("Show focuses the newly revealed story even when an existing story was published later", async () => {
  const first = currentWith();
  const latest = first.scenes[0].snapshot.feed.views.latest;
  const existing = first.scenes[0].snapshot.feed.stories.find(
    (item) => item.id === latest.latest[0],
  );
  if (!existing) throw new Error("current sample needs at least one Latest story");
  const server = serve(first);
  const newest = card(Number(existing.id), existing.headline, false, "2026-12-01T12:00:00+00:00");
  const lateArrival = card(
    931,
    "An earlier story newly checked by the feed",
    false,
    "2026-12-01T09:00:00+00:00",
  );
  const query = "GET /signal/api/feed?view=latest&window=1Y";
  server.replies.set(query, () => page([newest]));
  showLive("#/signal/main/feed/latest");
  await screen.findByRole("heading", { level: 1, name: "Latest" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  await screen.findByRole("heading", { name: newest.title });
  server.snapshot = currentWith((snapshot: (typeof first.scenes)[0]["snapshot"]) => {
    const id = String(lateArrival.id);
    arrival(id, lateArrival.title)(snapshot);
    const { top, latest } = snapshot.feed.views.latest;
    for (const view of [top, latest]) {
      view.shift();
      view.splice(1, 0, id);
    }
  });
  server.replies.set(query, () => page([newest, lateArrival]));
  await lookAgain();
  const show = await screen.findByRole("button", { name: "Show 1 new story" });
  await act(() => {
    show.focus();
    return Promise.resolve(fireEvent.click(show));
  });
  const newlyShown = await screen.findByRole("heading", { name: lateArrival.title });
  expect(newlyShown).toHaveFocus();
});

// Rendering 61 cards and running role queries takes longer on loaded CI shards.
it("Retry resumes a failed Show refresh through the prior three-page depth", async () => {
  const server = serve(currentWith());
  const time = "2026-12-01T12:00:00+00:00";
  const url = "GET /signal/api/feed?view=latest&window=1Y";
  const olderRequest = (after: number) =>
    url + "&" + new URLSearchParams({ before: `${time}|${String(after)}` }).toString();
  const result = (cards: Array<ReturnType<typeof card>>, total: number) => {
    const final = cards.at(-1)?.id;
    return page(
      cards,
      total,
      typeof final === "number" && final > 900 ? `${time}|${String(final)}` : null,
    );
  };
  const current = Array.from({ length: 61 }, (_, index) =>
    card(960 - index, `Credit news report ${String(960 - index)}`, false, time),
  );
  const arrivalStory = card(961, "A new matching credit story", false, time);
  const last = current.at(-1);
  if (!last) throw new Error("the archive needs a third page");
  const second = olderRequest(931);
  const third = olderRequest(901);
  const revisedSecond = olderRequest(932);
  const revisedThird = olderRequest(902);
  server.replies.set(url, () => result(current.slice(0, 30), 61));
  server.replies.set(second, () => result(current.slice(30, 60), 61));
  server.replies.set(third, () => result(current.slice(60), 61));

  showLive("#/signal/main/feed/latest");
  await screen.findByRole("heading", { level: 1, name: "Latest" });
  fireEvent.change(screen.getByRole("combobox", { name: "Time window" }), {
    target: { value: "1Y" },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Load more" }));
  await screen.findByRole("heading", { name: "Credit news report 901" });
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  await screen.findByRole("heading", { name: last.title });

  server.snapshot = currentWith(arrival(String(arrivalStory.id), arrivalStory.title));
  server.replies.set(url, () => result([arrivalStory, ...current.slice(0, 29)], 62));
  server.replies.set(revisedSecond, refusal(503, "Please try again"));
  server.replies.set(revisedThird, () => result(current.slice(59), 62));
  await lookAgain();
  const show = await screen.findByRole("button", { name: "Show 1 new story" });
  fireEvent.click(show);
  await screen.findByRole("heading", { name: arrivalStory.title });
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(server.calls).toContain(revisedSecond);

  server.replies.set(revisedSecond, () => result(current.slice(29, 59), 62));
  await act(() => Promise.resolve(fireEvent.click(retry)));
  expect.soft(server.calls).toContain(revisedThird);
  expect.soft(screen.queryByRole("heading", { name: last.title })).not.toBeNull();
}, 15_000);
