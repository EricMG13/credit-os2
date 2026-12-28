// E-SG-01 / E-SG-03 (SPEC-targets SG-007, SG-012): a follow that is accepted shows in the open For
// you list or behind its new-stories pill; a refused write's notice goes when the next write starts.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import {
  content,
  currentWith,
  refusal,
  sampleWith,
  serve,
  showLive,
  storyLike,
  type Snapshot,
} from "./test-helpers";

const FRESH = "Telecoms follow brings this story";
const star = (name: string) =>
  screen.getByRole("button", { name: new RegExp(`^(Follow|Unfollow) ${name}$`) });

/** Telecoms (topic 2) not yet followed, and the For you view without the story that following brings. */
function unfollowed(snapshot: Snapshot) {
  for (const topic of snapshot.channels.topics) if (topic.id === "2") topic.followed = false;
}

/** The same snapshot after the follow: Telecoms followed and one more story in For you. */
function followed(snapshot: Snapshot) {
  for (const topic of snapshot.channels.topics) if (topic.id === "2") topic.followed = true;
  snapshot.feed.stories.unshift(storyLike("901", FRESH));
  const view = snapshot.feed.views["for-you"];
  view.top.unshift("901");
  view.latest.unshift("901");
}

describe("E-SG-01: a follow while For you is open", () => {
  it("shows the new story or offers the new-stories pill without a reload", async () => {
    const service = serve(sampleWith(unfollowed));
    service.replies.set("POST /signal/api/topics/2/follow", () => {
      service.snapshot = sampleWith(followed);
      return Response.json({ following: true });
    });
    showLive("#/signal/main/feed/for-you");
    await screen.findByRole("heading", { level: 1, name: "For you" });
    fireEvent.click(star("Telecoms"));
    await waitFor(() => {
      const drawn = content().queryByText(FRESH) !== null;
      const pill = content().queryByRole("button", { name: /new stor(y|ies)/ }) !== null;
      expect(drawn || pill).toBe(true);
    });
  });
});

describe("E-SG-01: an unfollow while For you is open", () => {
  it("drops the story the topic brought, without a reload", async () => {
    const service = serve(sampleWith(followed));
    service.replies.set("DELETE /signal/api/topics/2/follow", () => {
      service.snapshot = sampleWith(unfollowed);
      return Response.json({ following: false });
    });
    showLive("#/signal/main/feed/for-you");
    await screen.findByText(FRESH);
    fireEvent.click(star("Telecoms"));
    await waitFor(() => {
      expect(content().queryByText(FRESH)).toBeNull();
    });
  });
});

describe("E-SG-03: a refused write's notice goes when the next write starts", () => {
  it("leaves no earlier error on Settings after a later accepted write", async () => {
    const service = serve(currentWith());
    service.replies.set(
      "POST /signal/api/groups/1/visibility",
      refusal(403, "only the owner may do that"),
    );
    showLive("#/signal/main/settings/groups");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    fireEvent.click(screen.getByRole("button", { name: /Visibility: Leveraged credit/ }));
    fireEvent.click(screen.getByRole("option", { name: "Members only" }));
    expect(await content().findByRole("alert")).toHaveTextContent("only the owner may do that");
    fireEvent.click(screen.getByRole("button", { name: "Rename: Shipping desk" }));
    const dialog = within(screen.getByRole("dialog", { name: "Rename Shipping desk" }));
    fireEvent.change(dialog.getByRole("textbox", { name: /^Name/ }), {
      target: { value: "Shipping desk 2" },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Rename group" }));
    await waitFor(() => {
      expect(service.writes()).toContain("POST /signal/api/groups/2/rename");
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(screen.queryByText("only the owner may do that")).toBeNull();
  });
});
