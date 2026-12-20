import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NoteMark } from "./NoteMark";

const mkRect = (x: number, y: number, width: number, height: number): DOMRect => ({
  x,
  y,
  width,
  height,
  left: x,
  top: y,
  right: x + width,
  bottom: y + height,
  toJSON: () => ({}),
});

const sizeDesc = {
  w: Object.getOwnPropertyDescriptor(window, "innerWidth"),
  h: Object.getOwnPropertyDescriptor(window, "innerHeight"),
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  if (sizeDesc.w) Object.defineProperty(window, "innerWidth", sizeDesc.w);
  if (sizeDesc.h) Object.defineProperty(window, "innerHeight", sizeDesc.h);
});

describe("NoteMark portal behaviour", () => {
  it("portals the dialog to document.body outside an overflow-hidden host", () => {
    render(
      <div data-testid="box" style={{ overflow: "hidden" }}>
        <NoteMark label="Note" text="Line" state="note" />
      </div>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Note" }));
    const dialog = screen.getByRole("dialog", { name: "Note" });
    expect(dialog.parentElement).toBe(document.body);
    expect(screen.getByTestId("box").contains(dialog)).toBe(false);
  });

  it("clamps, flips above near bottom, and repositions on resize and text change", () => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 400 });
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 300 });
    let anchor = mkRect(10, 240, 40, 20);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.getAttribute("role") === "dialog" ? mkRect(0, 0, 200, 80) : anchor;
    });
    const { rerender } = render(<NoteMark label="Note" text="Line" state="note" />);
    fireEvent.click(screen.getByRole("button", { name: "Note" }));
    const dialog = screen.getByRole("dialog", { name: "Note" });
    expect(dialog.style.left).toBe("8px");
    expect(dialog.style.top).toBe("156px");
    anchor = mkRect(370, 20, 50, 20);
    fireEvent(window, new Event("resize"));
    expect(dialog.style.left).toBe("192px");
    expect(dialog.style.top).toBe("44px");
    anchor = mkRect(120, 40, 40, 20);
    rerender(<NoteMark label="Note" text="Updated" state="note" />);
    expect(dialog.style.top).toBe("64px");
  });

  it("stays open when clicking inside the portalled dialog", () => {
    render(<NoteMark label="Note" text="Inside line" state="note" />);
    const btn = screen.getByRole("button", { name: "Note" });
    fireEvent.click(btn);
    const line = screen.getByText("Inside line");
    fireEvent.pointerDown(line);
    fireEvent.click(line);
    expect(screen.getByRole("dialog", { name: "Note" })).toBeTruthy();
    expect(btn.getAttribute("aria-expanded")).toBe("true");
  });

  it("closes on Tab restoring trigger focus, and closes on focusout", () => {
    render(
      <div>
        <NoteMark label="Note" text="Line" state="note" />
        <button type="button">Next</button>
      </div>,
    );
    const btn = screen.getByRole("button", { name: "Note" });
    const next = screen.getByRole("button", { name: "Next" });
    fireEvent.click(btn);
    const dialog = screen.getByRole("dialog", { name: "Note" });
    expect(document.activeElement).toBe(dialog);
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(screen.queryByRole("dialog", { name: "Note" })).toBeNull();
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(btn);
    fireEvent.click(btn);
    const reopened = screen.getByRole("dialog", { name: "Note" });
    fireEvent.focusOut(reopened, { relatedTarget: next });
    expect(screen.queryByRole("dialog", { name: "Note" })).toBeNull();
    expect(btn.getAttribute("aria-expanded")).toBe("false");
  });

  it("closes on ancestor scroll while ignoring scroll inside the dialog", () => {
    render(
      <div data-testid="scroller">
        <NoteMark label="Note" text="Line" state="note" />
      </div>,
    );
    const btn = screen.getByRole("button", { name: "Note" });
    fireEvent.click(btn);
    fireEvent.scroll(screen.getByRole("dialog", { name: "Note" }));
    expect(screen.getByRole("dialog", { name: "Note" })).toBeTruthy();
    fireEvent.scroll(screen.getByTestId("scroller"));
    expect(screen.queryByRole("dialog", { name: "Note" })).toBeNull();
    expect(btn.getAttribute("aria-expanded")).toBe("false");
  });

  it("registers passive capture scroll once across text updates", () => {
    const addSpy = vi.spyOn(window, "addEventListener");
    const removeSpy = vi.spyOn(window, "removeEventListener");
    const { rerender } = render(<NoteMark label="Note" text="Line" state="note" />);
    fireEvent.click(screen.getByRole("button", { name: "Note" }));
    const scrollCalls = () => addSpy.mock.calls.filter(([type]) => type === "scroll");
    const resizeCalls = () => addSpy.mock.calls.filter(([type]) => type === "resize");
    expect(scrollCalls().map(([, , options]) => options)).toEqual([
      { capture: true, passive: true },
    ]);
    expect(resizeCalls()).toHaveLength(1);
    const removeScrollBefore = removeSpy.mock.calls.filter(([type]) => type === "scroll").length;
    const removeResizeBefore = removeSpy.mock.calls.filter(([type]) => type === "resize").length;
    rerender(<NoteMark label="Note" text="Updated line" state="note" />);
    expect(screen.getByText("Updated line")).toBeTruthy();
    expect(scrollCalls()).toHaveLength(1);
    expect(resizeCalls()).toHaveLength(1);
    expect(removeSpy.mock.calls.filter(([type]) => type === "scroll")).toHaveLength(
      removeScrollBefore,
    );
    expect(removeSpy.mock.calls.filter(([type]) => type === "resize")).toHaveLength(
      removeResizeBefore,
    );
  });
});
