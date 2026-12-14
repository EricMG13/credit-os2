import { useState } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { vi } from "vitest";
import { Button } from "@/components/base/buttons/button";
import { SlideoutMenu } from "./slideout-menu";

function holdExit(dialog: HTMLElement) {
  const modal = dialog.parentElement;
  const overlay = modal?.parentElement;
  if (!modal || !overlay) throw new Error("Expected modal and overlay");
  let finish!: () => void;
  const promise = new Promise<void>((resolve) => {
    finish = resolve;
  });
  for (const element of [modal, overlay]) {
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

function open(side?: "left" | "right") {
  render(
    <SlideoutMenu.Trigger isOpen>
      <button type="button">Open</button>
      <SlideoutMenu aria-label="Panel" side={side}>
        <p>Content</p>
      </SlideoutMenu>
    </SlideoutMenu.Trigger>,
  );
  const modal = screen.getByRole("dialog", { name: "Panel" }).closest("[class*='inset-y-0']");
  const overlay = modal?.parentElement?.closest("[class*='fixed']");
  return { modal: modal as HTMLElement, overlay: overlay as HTMLElement };
}

function Harness() {
  const [active, setActive] = useState<string | null>(null);
  return (
    <>
      {["First", "Second"].map((label) => (
        <button
          key={label}
          type="button"
          onClick={() => {
            setActive(label);
          }}
        >
          {label}
        </button>
      ))}
      <SlideoutMenu
        isOpen={active !== null}
        isDismissable
        aria-label="Panel"
        onOpenChange={(isOpen) => {
          if (!isOpen) setActive(null);
        }}
      >
        {({ close }) => (
          <>
            <p>{active}</p>
            <button type="button" onClick={close}>
              Close
            </button>
          </>
        )}
      </SlideoutMenu>
    </>
  );
}

describe("SlideoutMenu side", () => {
  it("opens from the right unless told otherwise", () => {
    const { modal, overlay } = open();
    expect(modal.className).toContain("right-0");
    expect(modal.className).not.toContain("left-0");
    expect(overlay.className).toContain("justify-end");
  });

  it("opens from the left when asked", () => {
    const { modal, overlay } = open("left");
    expect(modal.className).toContain("left-0");
    expect(modal.className).not.toContain("right-0");
    expect(overlay.className).toContain("justify-start");
  });

  it("layers its overlay at z-50 above sticky z-30 headers", () => {
    const { overlay } = open();
    expect(overlay.className).toContain("z-50");
  });

  it("marks SlideoutMenu.Trigger overlay with data-motion='leaving' while exiting", async () => {
    render(
      <SlideoutMenu.Trigger>
        <Button color="secondary">Open</Button>
        <SlideoutMenu isDismissable aria-label="Trigger panel">
          {({ close }) => (
            <button type="button" onClick={close}>
              Close
            </button>
          )}
        </SlideoutMenu>
      </SlideoutMenu.Trigger>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const dialog = screen.getByRole("dialog", { name: "Trigger panel" });
    const finish = holdExit(dialog);
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(dialog.parentElement?.parentElement).toHaveAttribute("data-motion", "leaving");
    await finish();
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
  });

  it("re-focuses dialog on mid-exit reopen from a focused trigger so Escape closes and restores to it", async () => {
    render(<Harness />);
    const first = screen.getByRole("button", { name: "First" });
    const second = screen.getByRole("button", { name: "Second" });
    act(() => {
      first.focus();
    });
    fireEvent.click(first);
    const dialog = screen.getByRole("dialog", { name: "Panel" });
    const finish = holdExit(dialog);
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    act(() => {
      second.focus();
    });
    fireEvent.click(second);
    expect(dialog).toHaveTextContent("Second");
    await waitFor(() => {
      expect(dialog.contains(document.activeElement)).toBe(true);
    });
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await finish();
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    await waitFor(() => expect(second).toHaveFocus());
  });

  it("recovers dialog focus when transitioncancel wedges runAfterTransition before virtual reopen", async () => {
    vi.useFakeTimers();
    const { unmount } = render(<Harness />);
    const first = screen.getByRole("button", { name: "First" });
    const second = screen.getByRole("button", { name: "Second" });
    try {
      act(() => {
        first.focus();
      });
      fireEvent.click(first);
      const dialog = screen.getByRole("dialog", { name: "Panel" });
      for (const propertyName of ["border-top-color", "border-bottom-color"]) {
        fireEvent(
          first,
          Object.assign(new Event("transitionrun", { bubbles: true }), { propertyName }),
        );
      }
      for (const propertyName of ["border-top-color", "border-bottom-color"]) {
        fireEvent(
          first,
          Object.assign(new Event("transitioncancel", { bubbles: true }), { propertyName }),
        );
      }
      const finish = holdExit(dialog);
      fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
      act(() => {
        second.click();
      });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(500);
      });
      expect(dialog).toHaveTextContent("Second");
      expect(dialog.contains(document.activeElement)).toBe(true);
      fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
      await finish();
      await act(async () => {
        await vi.runAllTimersAsync();
      });
      expect(screen.queryByRole("dialog", { name: "Panel" })).toBeNull();
    } finally {
      fireEvent(
        first,
        Object.assign(new Event("transitionend", { bubbles: true }), {
          propertyName: "border-bottom-color",
        }),
      );
      unmount();
      vi.useRealTimers();
    }
  });
});
