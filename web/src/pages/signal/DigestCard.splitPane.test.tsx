import assert from "node:assert/strict";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DigestCard } from "./DigestCard";
import { StoryCard } from "./StoryCard";
import type { SignalDigestCard, SignalScene, SignalStory } from "./slice";
import { readSlice } from "./slice";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { show, withMain, type Json } from "./test-helpers";

const digestA: SignalDigestCard = {
  id: "digest-card-a",
  digestId: "weekly-brief",
  issueId: "week-13-nov",
  digestName: "Weekly brief",
  monogram: "WB",
  title: "Leveraged credit: the week to 13 November",
  date: "Fri 13 Nov",
  unread: false,
  ai: true,
  points: [{ number: "1", lead: "Credit spreads widened over the week" }],
  summary: null,
  nothing: null,
};

const digestB: SignalDigestCard = {
  id: "digest-card-b",
  digestId: "daily-ratings",
  issueId: "rating-13-nov",
  digestName: "Daily ratings",
  monogram: "DR",
  title: "Rating actions: 13 November",
  date: "Fri 13 Nov",
  unread: false,
  ai: false,
  points: [],
  summary: null,
  nothing: "No rating action reached this digest's sources on 13 November.",
};

function twoDigestFeed() {
  return withMain(({ snapshot }) => {
    const view = snapshot.feed.views["for-you"] as unknown as Record<string, Json>;
    const daily = snapshot.digests.find((d) => d.id === "daily-ratings");
    assert.ok(daily, "main scene has daily-ratings digest");
    (daily.issues as unknown as Record<string, Json>[]).push({
      id: "rating-13-nov",
      title: digestB.title,
      date: "Fri 13 Nov",
      ai: false,
      summary: null,
      nothing: digestB.nothing,
      points: [],
    });
    (snapshot.feed as unknown as { digests: SignalDigestCard[] }).digests = [digestA, digestB];
    view["top"] = [digestA.id, digestB.id];
    view["latest"] = [digestB.id, digestA.id];
    view["shown"] = 2;
    view["waiting"] = null;
    view["older"] = [];
  });
}

function mainSceneAndStories(): { scene: SignalScene; storyA: SignalStory; storyB: SignalStory } {
  const parsed = readSlice(fixture.slice);
  assert.equal(parsed.kind, "ok");
  const scene = parsed.data.scenes[0];
  assert.ok(scene, "fixture has a main scene");
  const storyA = scene.snapshot.feed.stories[0];
  const storyB = scene.snapshot.feed.stories[1];
  assert.ok(storyA && storyB, "fixture has at least two stories");
  return { scene, storyA, storyB };
}

afterEach(() => {
  cleanup();
});

describe("ChangeMark entity keying for unkeyed callers", () => {
  it("does not fire a bogus arrival ChangeMark when switching digests in Split Pane", async () => {
    show("/signal/main/feed/for-you", twoDigestFeed());

    fireEvent.click(await screen.findByRole("button", { name: "Split pane" }));

    const list = screen.getByRole("region", { name: "Updates list" });
    const pane = screen.getByRole("complementary", { name: "Reading pane" });
    expect(within(pane).getByRole("heading", { level: 2, name: digestA.title })).toBeVisible();
    expect(pane.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);

    fireEvent.click(within(list).getByRole("button", { name: new RegExp(digestB.title) }));

    expect(within(pane).getByRole("heading", { level: 2, name: digestB.title })).toBeVisible();
    expect(pane.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);
  });

  it("remounts ChangeMark cleanly when an unkeyed DigestCard or StoryCard switches entities without arrival", () => {
    const { container: digestHost, rerender: rerenderDigest } = render(
      <DigestCard digest={digestA} href="#/signal/main/digest/weekly-brief" />,
    );
    expect(digestHost.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);

    rerenderDigest(<DigestCard digest={digestB} href="#/signal/main/digest/daily-ratings" />);
    expect(digestHost.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);

    const { container: arrivalHost } = render(
      <DigestCard digest={digestB} href="#/signal/main/digest/daily-ratings" arrival="reveal" />,
    );
    expect(arrivalHost.querySelectorAll('[data-motion="mark"]')).toHaveLength(1);

    const { scene, storyA, storyB } = mainSceneAndStories();
    const save = { on: () => false, toggle: () => undefined };
    const onShared = () => undefined;
    const { container: storyHost, rerender: rerenderStory } = render(
      <StoryCard story={storyA} scene={scene} writer={false} save={save} onShared={onShared} />,
    );
    expect(storyHost.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);

    rerenderStory(
      <StoryCard story={storyB} scene={scene} writer={false} save={save} onShared={onShared} />,
    );
    expect(storyHost.querySelectorAll('[data-motion="mark"]')).toHaveLength(0);
  });
});
