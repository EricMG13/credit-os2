// The name dialog: wording from the predecessor, focus from the lessons, no write anywhere.
import { screen } from "@testing-library/react";
import { show } from "./test-helpers";

function showScene(scene: string) {
  return show(`/signal/${scene}/feed/for-you`);
}

describe("the account badge", () => {
  afterEach(() => {
    window.location.hash = "";
  });

  it("shows the snapshot identity without opening a name dialog", () => {
    showScene("main");
    expect(screen.getByText("Mara L")).toBeInTheDocument();
    expect(screen.getByText("Writer")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Your name" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mara L/ })).toBeNull();
  });

  it("shows a safe account fallback when an older snapshot has no name", () => {
    showScene("no-name");
    expect(screen.getByText("Account")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Your name" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Set your name/ })).toBeNull();
    expect(screen.queryByRole("textbox", { name: /Display name/ })).toBeNull();
  });
});
