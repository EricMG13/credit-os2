import { act, render, screen } from "@testing-library/react";
import { MotionConfigContext, MotionGlobalConfig } from "motion/react";
import { useContext } from "react";
import type { ComponentType, PropsWithChildren } from "react";
import { afterEach, expect, test, vi } from "vitest";

const query = "(prefers-reduced-motion: reduce)";

function preference(initial: boolean) {
  let matches = initial;
  const media = Object.assign(new EventTarget(), {
    media: query,
    addListener() {},
    removeListener() {},
  });
  Object.defineProperty(media, "matches", { get: () => matches });
  vi.stubGlobal("matchMedia", (requested: string) => {
    expect(requested).toBe(query);
    return media;
  });
  return (next: boolean) => {
    matches = next;
    media.dispatchEvent(Object.assign(new Event("change"), { matches, media: query }));
  };
}

async function loadRoot() {
  vi.resetModules();
  const roots = import.meta.glob<{ MotionRoot: ComponentType<PropsWithChildren> }>(
    "./MotionRoot.tsx",
  );
  const load = roots["./MotionRoot.tsx"];
  if (!load) throw new Error("MotionRoot is missing from the baseline");
  return (await load()).MotionRoot;
}

function Reader() {
  return <p>Reader preference {useContext(MotionConfigContext).reducedMotion}</p>;
}

afterEach(() => {
  vi.unstubAllGlobals();
  MotionGlobalConfig.skipAnimations = true;
});

test("H9 sets skipAnimations before the first render and supplies always under reduce", async () => {
  preference(true);
  MotionGlobalConfig.skipAnimations = false;
  const MotionRoot = await loadRoot();

  expect(MotionGlobalConfig.skipAnimations).toBe(true);
  render(
    <MotionRoot>
      <Reader />
    </MotionRoot>,
  );
  expect(screen.getByText("Reader preference always")).toBeVisible();
});

test("a non-matching preference supplies user and preserves the skip flag through unmount", async () => {
  preference(false);
  MotionGlobalConfig.skipAnimations = true;
  const MotionRoot = await loadRoot();

  const { unmount } = render(
    <MotionRoot>
      <Reader />
    </MotionRoot>,
  );
  expect(screen.getByText("Reader preference user")).toBeVisible();
  expect(MotionGlobalConfig.skipAnimations).toBe(true);
  unmount();
  expect(MotionGlobalConfig.skipAnimations).toBe(true);
});

test("a matching change sets the skip flag synchronously and switching back leaves it set", async () => {
  const change = preference(false);
  MotionGlobalConfig.skipAnimations = false;
  const MotionRoot = await loadRoot();
  render(
    <MotionRoot>
      <Reader />
    </MotionRoot>,
  );
  expect(screen.getByText("Reader preference user")).toBeVisible();

  act(() => {
    change(true);
    expect(MotionGlobalConfig.skipAnimations).toBe(true);
  });
  expect(screen.getByText("Reader preference always")).toBeVisible();
  act(() => {
    change(false);
  });
  expect(screen.getByText("Reader preference user")).toBeVisible();
  expect(MotionGlobalConfig.skipAnimations).toBe(true);
});

test("children render with no matchMedia API", async () => {
  vi.stubGlobal("matchMedia", undefined);
  const MotionRoot = await loadRoot();
  render(
    <MotionRoot>
      <Reader />
    </MotionRoot>,
  );
  expect(screen.getByText("Reader preference user")).toBeVisible();
});
