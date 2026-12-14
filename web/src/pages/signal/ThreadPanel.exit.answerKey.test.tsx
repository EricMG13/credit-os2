import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { settled, show } from "./test-helpers";

const group = "/signal/main/group/leveraged-credit";
const corvane = "Corvane Packaging to close two plants as volumes fall";

function holdExit(dialog: HTMLElement) {
  const panel = dialog.parentElement;
  const backdrop = panel?.parentElement;
  if (!panel || !backdrop) throw new Error("Expected the Signal modal and overlay");
  // jsdom has no WAAPI. Keep React Aria's real completion path pending until the test releases it.
  let finish!: () => void;
  const promise = new Promise<void>((resolve) => {
    finish = resolve;
  });
  for (const element of [panel, backdrop]) {
    Object.defineProperty(element, "getAnimations", {
      value: () => [{ playState: "running", finished: promise }],
    });
  }
  return () =>
    act(() => {
      finish();
      return promise;
    });
}

it.each(["Close thread", "Escape"] as const)(
  "keeps a direct-linked thread painted on %s and restores its Open thread link",
  async (action) => {
    show(group + "/thread/corvane-thread");
    const dialog = screen.getByRole("dialog", { name: "Thread" });
    const finish = holdExit(dialog);
    if (action === "Escape") fireEvent.keyDown(dialog, { key: "Escape" });
    else fireEvent.click(within(dialog).getByRole("button", { name: action }));

    await waitFor(() => {
      expect(window.location.hash).toBe("#" + group);
    });
    await settled();
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveTextContent(corvane);
    await finish();
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    await settled();
    expect(screen.getByRole("link", { name: "Open thread: " + corvane })).toHaveFocus();
  },
);

it("keeps the not-found message through exit and returns focus to Signal content", async () => {
  show(group + "/thread/nowhere");
  const dialog = screen.getByRole("dialog", { name: "Thread not found" });
  const finish = holdExit(dialog);
  fireEvent.click(within(dialog).getByRole("button", { name: "Close thread" }));
  await waitFor(() => {
    expect(window.location.hash).toBe("#" + group);
  });
  await settled();
  expect(dialog).toBeInTheDocument();
  expect(dialog).toHaveTextContent("This thread does not exist or is not open to you.");
  await finish();
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  await settled();
  expect(document.activeElement?.id).toBe("signal-content");
});
