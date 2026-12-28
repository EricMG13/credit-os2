import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, renderHook } from "@testing-library/react";
import { useTheme } from "./theme";

const INIT_SCRIPT = readFileSync(
  resolve(import.meta.dirname, "../../public/assets/theme-init.js"),
  "utf8",
);

type Listener = () => void;
function stubMedia(initialDark: boolean) {
  let dark = initialDark;
  const listeners = new Set<Listener>();
  window.matchMedia = ((query: string) => ({
    get matches() {
      return dark && query.includes("dark");
    },
    media: query,
    addEventListener: (_: string, fn: Listener) => listeners.add(fn),
    removeEventListener: (_: string, fn: Listener) => listeners.delete(fn),
  })) as unknown as typeof window.matchMedia;
  return {
    set(next: boolean) {
      dark = next;
      listeners.forEach((fn) => {
        fn();
      });
    },
    count: () => listeners.size,
  };
}

beforeEach(() => {
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("useTheme", () => {
  it("follows the OS while the choice is system and stops listening on unmount", () => {
    const media = stubMedia(false);
    window.localStorage.setItem("credit-os:theme", "system");
    const { result, unmount } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("system");
    expect(document.documentElement.dataset.theme).toBe("light");
    act(() => {
      media.set(true);
    });
    expect(document.documentElement.dataset.theme).toBe("dark");
    unmount();
    expect(media.count()).toBe(0);
  });

  it("treats an unknown stored value as light", () => {
    stubMedia(true);
    window.localStorage.setItem("credit-os:theme", "sepia");
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("defaults to light when nothing is stored, even if the OS is dark", () => {
    stubMedia(true);
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("writes the choice, applies it at once and ignores the OS afterwards", () => {
    const media = stubMedia(false);
    const { result } = renderHook(() => useTheme());
    act(() => {
      result.current[1]("dim");
    });
    expect(window.localStorage.getItem("credit-os:theme")).toBe("dim");
    expect(document.documentElement.dataset.theme).toBe("dim");
    expect(media.count()).toBe(0);
    act(() => {
      media.set(true);
    });
    expect(document.documentElement.dataset.theme).toBe("dim");
  });

  it("keeps the in-memory choice and warns when storage rejects writes", () => {
    stubMedia(false);
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });
    const { result } = renderHook(() => useTheme());
    act(() => {
      result.current[1]("dark");
    });
    expect(result.current[0]).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(warn).toHaveBeenCalled();
    vi.restoreAllMocks();
  });
});

describe("theme-init.js", () => {
  const run = () => {
    window.eval(INIT_SCRIPT);
    return document.documentElement.getAttribute("data-theme");
  };

  it("paints light when nothing is stored, whatever the OS scheme", () => {
    stubMedia(true);
    expect(run()).toBe("light");
    stubMedia(false);
    expect(run()).toBe("light");
  });

  it("resolves a stored system choice from the OS scheme", () => {
    window.localStorage.setItem("credit-os:theme", "system");
    stubMedia(true);
    expect(run()).toBe("dark");
    stubMedia(false);
    expect(run()).toBe("light");
  });

  it("lets a stored choice beat the OS, and treats an unknown value as light", () => {
    stubMedia(true);
    window.localStorage.setItem("credit-os:theme", "dim");
    expect(run()).toBe("dim");
    window.localStorage.setItem("credit-os:theme", "sepia");
    expect(run()).toBe("light");
  });

  it("falls back to light when storage throws, and logs it", () => {
    stubMedia(true);
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(run()).toBe("light");
    expect(warn).toHaveBeenCalledWith(
      "Could not read display preference credit-os:theme",
      expect.any(Error),
    );
    vi.restoreAllMocks();
  });
});
