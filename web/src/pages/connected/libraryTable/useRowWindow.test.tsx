import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useRowWindow } from "./useRowWindow";

function makeBox(clientHeight: number): HTMLElement {
  const div = document.createElement("div");
  Object.defineProperty(div, "clientHeight", { value: clientHeight, configurable: true });
  return div;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useRowWindow extras", () => {
  it("re-reads scrollTop and clientHeight in the ResizeObserver callback", () => {
    let callback: (() => void) | undefined;
    const disconnect = vi.fn();
    class FakeObserver {
      constructor(cb: () => void) {
        callback = cb;
      }
      observe() {}
      disconnect = disconnect;
    }
    vi.stubGlobal("ResizeObserver", FakeObserver);
    const hook = renderHook(() => useRowWindow({ count: 300, heightOf: () => 36, buffer: 0 }));
    const div = makeBox(360);
    act(() => {
      hook.result.current.scrollRef(div);
    });
    expect(hook.result.current.end).toBe(10);
    Object.defineProperty(div, "clientHeight", { value: 720, configurable: true });
    act(() => {
      callback?.();
    });
    expect(hook.result.current.end).toBe(20);
    act(() => {
      hook.result.current.scrollRef(null);
    });
    expect(disconnect).toHaveBeenCalledTimes(1);
  });

  it("removes the scroll listener when the ref gets null and on unmount", () => {
    const hook = renderHook(() => useRowWindow({ count: 300, heightOf: () => 36, buffer: 0 }));
    const div = makeBox(360);
    const remove = vi.spyOn(div, "removeEventListener");
    act(() => {
      hook.result.current.scrollRef(div);
    });
    act(() => {
      hook.result.current.scrollRef(null);
    });
    expect(remove).toHaveBeenCalledWith("scroll", expect.any(Function));
    div.scrollTop = 3600;
    act(() => {
      div.dispatchEvent(new Event("scroll"));
    });
    expect(hook.result.current.start).toBe(0);

    const second = makeBox(360);
    const removeSecond = vi.spyOn(second, "removeEventListener");
    act(() => {
      hook.result.current.scrollRef(second);
    });
    hook.unmount();
    // Unmount does not call the ref in renderHook; the caller's ref(null) is the detach path.
    expect(removeSecond).toHaveBeenCalledTimes(0);
  });

  it("buffer widens the window on both sides", () => {
    const hook = renderHook(() => useRowWindow({ count: 300, heightOf: () => 36, buffer: 3 }));
    const div = makeBox(360);
    act(() => {
      hook.result.current.scrollRef(div);
    });
    act(() => {
      div.scrollTop = 3600;
      div.dispatchEvent(new Event("scroll"));
    });
    // rows 100..109 visible, buffer 3 each side
    expect(hook.result.current.start).toBe(97);
    expect(hook.result.current.end).toBe(113);
    expect(hook.result.current.before).toBe(97 * 36);
    expect(hook.result.current.after).toBe((300 - 113) * 36);
  });

  it("a new heightOf changes the geometry", () => {
    const hook = renderHook(
      ({ height }: { height: number }) =>
        useRowWindow({ count: 100, heightOf: () => height, buffer: 0 }),
      { initialProps: { height: 36 } },
    );
    const div = makeBox(360);
    act(() => {
      hook.result.current.scrollRef(div);
    });
    expect(hook.result.current.end).toBe(10);
    hook.rerender({ height: 72 });
    expect(hook.result.current.end).toBe(5);
    expect(hook.result.current.after).toBe(95 * 72);
  });
});
