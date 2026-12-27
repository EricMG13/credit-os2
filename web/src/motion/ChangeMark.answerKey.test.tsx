import assert from "node:assert/strict";
import { act, cleanup, render } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import type { ComponentProps, ComponentType } from "react";
import { expectTypeOf } from "vitest";
import type { ChangeMark as ChangeMarkComponent } from "./ChangeMark";
import * as tokens from "./tokens";

type MarkProps = {
  signal: number | string | null | undefined;
  appear?: boolean;
  variant?: "edge" | "backing";
  className?: string;
};

// The key reports the missing module on the base without preventing the other tests from running.
const modules = import.meta.glob<{ ChangeMark: ComponentType<MarkProps> }>("./ChangeMark.tsx", {
  eager: true,
});
const markOf = (host: HTMLElement) => host.querySelector('[data-motion="mark"]');

function Host(props: MarkProps) {
  const ChangeMark = modules["./ChangeMark.tsx"]?.ChangeMark;
  assert.ok(ChangeMark, "S16b ChangeMark module is missing");
  return (
    <div className="relative">
      <span>42</span>
      <ChangeMark
        signal={props.signal}
        appear={props.appear}
        variant={props.variant}
        className={props.className}
      />
    </div>
  );
}

function markClock(skip: boolean) {
  MotionGlobalConfig.skipAnimations = skip;
  // Motion captured the native RAF before this test. Advance its performance clock along with
  // the hold timer and let the native frame consume each elapsed step.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
}

async function frame(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
    await new Promise(requestAnimationFrame);
  });
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  MotionGlobalConfig.skipAnimations = true;
});

it("exports the one-second hold from motion tokens and gives callers no timing props", () => {
  expect(tokens).toHaveProperty("MARK_HOLD", 1);
  type PublicProps = ComponentProps<typeof ChangeMarkComponent>;
  expectTypeOf<PublicProps>().toExtend<MarkProps>();
  expectTypeOf<Exclude<keyof PublicProps, keyof MarkProps>>().toEqualTypeOf<never>();
});

it.each([0, "a"])("draws no mark on mount with signal %s alone", (signal) => {
  const { container, rerender } = render(<Host signal={signal} />);
  expect(markOf(container)).toBeNull();
  rerender(<Host signal={signal} />);
  expect(markOf(container)).toBeNull();
});

it("marks a signal change with a textless, pointer-transparent span beside the figure", () => {
  const { container, rerender } = render(<Host signal={0} variant="backing" />);
  rerender(<Host signal={1} variant="backing" />);
  const mark = markOf(container);
  assert.ok(mark, "a post-mount signal change displays the mark immediately");
  expect(mark.tagName).toBe("SPAN");
  expect(mark).toHaveAttribute("aria-hidden", "true");
  expect(mark).toHaveClass("pointer-events-none", "absolute");
  expect(mark.parentElement).toHaveClass("relative");
  expect(mark).toBeEmptyDOMElement();
  expect(mark.parentElement).toHaveTextContent(/^42$/);
});

it("keeps a parent-tracked arrival opaque for 1 s and then skips the fade under reduced motion", async () => {
  markClock(true);
  const { container, rerender } = render(<Host signal="arrival" appear variant="edge" />);
  const mark = markOf(container);
  assert.ok(mark, "an explicit parent-tracked arrival displays the mark");
  expect(mark).toHaveClass("w-0.5", "bg-action");
  await frame(999);
  expect(getComputedStyle(mark).opacity).toBe("1");
  expect(mark).toBeInTheDocument();
  await frame(1);
  await frame(0);
  await frame(0);
  expect(markOf(container)).toBeNull();
  rerender(<Host signal="arrival" appear variant="edge" />);
  expect(markOf(container)).toBeNull();
});

it("holds for 1 s and fades over the next 200 ms when animation is enabled", async () => {
  markClock(false);
  const { container, rerender } = render(<Host signal="before" />);
  rerender(<Host signal="after" />);
  const mark = markOf(container);
  assert.ok(mark, "a changed signal begins the hold");
  await frame(999);
  expect(getComputedStyle(mark).opacity).toBe("1");
  await frame(1);
  // Let React commit the exit and Motion resolve the keyframes at the hold boundary.
  await frame(0);
  await frame(0);
  await frame(100);
  const opacity = Number(getComputedStyle(mark).opacity);
  expect(opacity).toBeGreaterThan(0);
  expect(opacity).toBeLessThan(1);
  await frame(80);
  expect(mark).toBeInTheDocument();
  await frame(20);
  // Let the exit completion reach React without adding time to the fade.
  await frame(0);
  expect(markOf(container)).toBeNull();
});

it("cancels a pending hold on unmount", () => {
  markClock(true);
  const { container, rerender, unmount } = render(<Host signal={0} />);
  const baseline = vi.getTimerCount();
  rerender(<Host signal={1} />);
  expect(markOf(container)).not.toBeNull();
  expect(vi.getTimerCount()).toBeGreaterThan(baseline);
  unmount();
  expect(vi.getTimerCount()).toBe(baseline);
});
