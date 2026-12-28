import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MAX_WINDOW_ROWS, useRowWindow } from "./useRowWindow";
import type { RowWindowOptions } from "./useRowWindow";

const boxes: HTMLElement[] = [];

afterEach(() => {
  for (const box of boxes.splice(0)) box.remove();
});

function makeBox(clientHeight: number): HTMLElement {
  const div = document.createElement("div");
  document.body.appendChild(div);
  Object.defineProperty(div, "clientHeight", { value: clientHeight, configurable: true });
  boxes.push(div);
  return div;
}

function setup(options: RowWindowOptions, boxHeight: number) {
  const hook = renderHook(() => useRowWindow(options));
  const div = makeBox(boxHeight);
  act(() => {
    hook.result.current.scrollRef(div);
  });
  const scrollTo = (s: number) => {
    act(() => {
      div.scrollTop = s;
      div.dispatchEvent(new Event("scroll"));
    });
  };
  return { result: hook.result, div, scrollTo };
}

/** Independent geometry: heights, prefix sums and the visible rows, per the spec's formula. */
function geometry(heights: readonly number[], offset: number) {
  const top = [0];
  for (const h of heights) top.push((top[top.length - 1] ?? 0) + h);
  const total = top[heights.length] ?? 0;
  const visible = (s: number, h: number) => {
    const rows: number[] = [];
    for (let i = 0; i < heights.length; i += 1) {
      const rowTop = offset + (top[i] ?? 0);
      const rowEnd = offset + (top[i + 1] ?? 0);
      if (rowEnd > s && rowTop < s + h) rows.push(i);
    }
    return rows;
  };
  return { top, total, visible };
}

function expectVisibleInside(visible: readonly number[], start: number, end: number) {
  for (const i of visible) {
    expect(i).toBeGreaterThanOrEqual(start);
    expect(i).toBeLessThan(end);
  }
}

describe("S5 key 2: useRowWindow", () => {
  const uniform = Array.from({ length: 300 }, () => 36);
  const uniformOptions = (): RowWindowOptions => ({
    count: 300,
    heightOf: () => 36,
    offset: 40,
  });

  it("1: draws fewer than 60 rows, every visible row, and keeps the spacer sum at every scroll", () => {
    const { result, scrollTo } = setup(uniformOptions(), 900);
    const geo = geometry(uniform, 40);
    const positions: number[] = [];
    for (let s = 0; s < 9940 && positions.length < 1000; s += 36) positions.push(s);
    positions.push(9940);
    expect(positions.length).toBeLessThan(1000);
    for (const s of positions) {
      scrollTo(s);
      const { start, end, before, after } = result.current;
      expect(end - start).toBeLessThan(60);
      expectVisibleInside(geo.visible(s, 900), start, end);
      expect(before + 36 * (end - start) + after).toBe(10800);
    }
  });

  it("2: at the bottom of the box the window ends at the last row", () => {
    const { result, scrollTo } = setup(uniformOptions(), 900);
    scrollTo(9940);
    expect(result.current.end).toBe(300);
  });

  it("3: scrollToIndex sets scrollTop and the window at once", () => {
    const { result, div } = setup(uniformOptions(), 900);
    act(() => {
      result.current.scrollToIndex(299);
    });
    expect(div.scrollTop).toBe(9940);
    expect(result.current.end).toBe(300);
    act(() => {
      result.current.scrollToIndex(0);
    });
    expect(div.scrollTop).toBe(0);
    expect(result.current.start).toBe(0);
  });

  it("4: mixed row heights keep every visible row drawn and before exact", () => {
    const heights = Array.from({ length: 100 }, (_, i) => (i % 5 === 0 ? 120 : 36));
    const geo = geometry(heights, 40);
    const { result, scrollTo } = setup(
      { count: 100, heightOf: (i) => (i % 5 === 0 ? 120 : 36), buffer: 2, offset: 40 },
      300,
    );
    const max = geo.total + 40 - 300;
    const positions: number[] = [];
    for (let s = 0; s <= max && positions.length < 1000; s += 30) positions.push(s);
    if (positions[positions.length - 1] !== max) positions.push(max);
    expect(positions.length).toBeLessThan(1000);
    for (const s of positions) {
      scrollTo(s);
      const { start, end, before, after } = result.current;
      expectVisibleInside(geo.visible(s, 300), start, end);
      const drawn = heights.slice(start, end).reduce((a, b) => a + b, 0);
      expect(before + drawn + after).toBe(geo.total);
      expect(before).toBe(heights.slice(0, start).reduce((a, b) => a + b, 0));
    }
  });

  it("5: with no box attached the window is s = 0, h = 0", () => {
    const { result } = renderHook(() => useRowWindow(uniformOptions()));
    const { start, end, before, after } = result.current;
    expect(start).toBe(0);
    expect(end).toBe(8);
    expect(before + 36 * (end - start) + after).toBe(10800);
  });

  it("6: more rows than MAX_WINDOW_ROWS throws a RangeError", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const mount = () => renderHook(() => useRowWindow({ count: 10_001, heightOf: () => 36 }));
      expect(mount).toThrow(RangeError);
      expect(mount).toThrow(/10,?001/);
    } finally {
      spy.mockRestore();
    }
  });

  it("7: the row limit is 10,000", () => {
    expect(MAX_WINDOW_ROWS).toBe(10_000);
  });
});
