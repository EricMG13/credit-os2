// Audit S14.2: one name for a control or a kind (E-SG-05..08). Expected words are the SPEC's.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { show } from "../test-helpers";
import { MessageList } from "../parts/Messages";
import type { SignalComment } from "../slice";
import { format2With, serve, showLive, type Snapshot } from "./test-helpers";

const comment = (own: boolean, name: string): SignalComment => ({
  id: own ? "m" : "o",
  author: { initials: "AB", name },
  own,
  time: null,
  text: "Text.",
  edited: false,
  removed: false,
  reactions: [],
  replies: [],
});

describe("names and copy (E-SG-05..08)", () => {
  it("E-SG-06: an Admin's remove control says whose comment it removes", () => {
    render(
      <MessageList
        comments={[comment(true, "Mara L"), comment(false, "Tobias O")]}
        onReply={null}
        isPressed={() => false}
        onToggle={() => undefined}
        onModerate={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: "Remove your comment" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Remove comment by Tobias O" })).toBeVisible();
  });

  it("E-SG-05: replying to your own comment says so, in the banner and the status", () => {
    show("/signal/main/group/leveraged-credit/thread/corvane-thread");
    const panel = screen.getByRole("dialog", { name: "Thread" });
    const box = () => within(panel).getByRole("textbox", { name: "Write a comment" });
    fireEvent.change(box(), { target: { value: "Mine." } });
    fireEvent.click(within(panel).getByRole("button", { name: "Send" }));
    const mine = within(panel).getByText("Mine.").closest("li") as HTMLElement;
    fireEvent.click(within(mine).getByRole("button", { name: /^Reply to / }));
    expect(within(panel).getByText("Replying to your comment")).toBeInTheDocument();
    fireEvent.change(box(), { target: { value: "Again." } });
    fireEvent.click(within(panel).getByRole("button", { name: "Send" }));
    expect(within(panel).getByRole("status")).toHaveTextContent("Reply to your comment posted");
  });

  it("E-SG-07: the feed's kind choices use the service's words", () => {
    show("/signal/main/feed/for-you");
    const choice = within(screen.getByRole("combobox", { name: "Kind of story" }));
    const names = choice.getAllByRole("option").map((option) => option.textContent);
    expect(names).toContain("Regulatory cases");
    expect(names).toContain("Rating actions");
    expect(names).not.toContain("Regulators");
    expect(names).not.toContain("Ratings");
  });

  it("E-SG-08: each Sources row's buttons name their source", async () => {
    const admin = (s: Snapshot) => {
      s.viewer.profileType = "admin";
      s.viewer.role = "writer";
      s.viewer.roleLabel = "Admin";
    };
    serve(format2With(admin));
    showLive("#/signal/main/settings/sources");
    const row = await screen.findByRole("row", { name: /Harbour Wire/ });
    expect(within(row).getByRole("button", { name: "Import feed: Harbour Wire" })).toBeVisible();
    expect(within(row).getByRole("button", { name: "Pause: Harbour Wire" })).toBeVisible();
    const proposed = await screen.findByRole("row", { name: /Freight Monitor/ });
    expect(
      within(proposed).getByRole("button", { name: "Approve: Freight Monitor" }),
    ).toBeVisible();
  });
});
