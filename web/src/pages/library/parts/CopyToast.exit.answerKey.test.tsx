import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { CopyProvider, useCopy } from "./CopyToast";

const dwell = 4000;
const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

function CopyControls() {
  const copy = useCopy();
  return (
    <>
      <button type="button" onClick={() => void copy("FY2026", "The period")}>
        Copy period
      </button>
      <button type="button" onClick={() => void copy("USD", "The currency")}>
        Copy currency
      </button>
    </>
  );
}

function draw(writeText: (text: string) => Promise<void>) {
  // jsdom has no system clipboard. Replace only that browser boundary.
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  return render(
    <CopyProvider>
      <CopyControls />
    </CopyProvider>,
  );
}

async function copy(name: string) {
  await act(() => {
    fireEvent.click(screen.getByRole("button", { name }));
    return Promise.resolve();
  });
}

function checkLeaving(toast: HTMLElement) {
  expect(toast).not.toHaveAttribute("role");
  expect(toast).toHaveAttribute("aria-hidden", "true");
  expect(toast).toHaveAttribute("inert");
  expect(toast).toHaveAttribute("data-motion", "leaving");
}

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
  vi.useRealTimers();
  if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});

it.each([
  { role: "status", otherRole: "alert", refusal: false, title: "Copied" },
  { role: "alert", otherRole: "status", refusal: true, title: "Could not copy" },
])("marks the active $role and preserves its announcement and positioning", async (outcome) => {
  const writeText = vi.fn<(text: string) => Promise<void>>();
  if (outcome.refusal) writeText.mockRejectedValue(new DOMException("Denied", "NotAllowedError"));
  else writeText.mockResolvedValue(undefined);
  draw(writeText);

  await copy("Copy period");
  const toast = screen.getByRole(outcome.role);
  expect(toast).toHaveTextContent(outcome.title);
  expect(toast).toHaveTextContent(
    outcome.refusal ? "The period was not copied." : "The period is on your clipboard.",
  );
  expect(writeText).toHaveBeenCalledExactlyOnceWith("FY2026");
  expect(screen.queryByRole(outcome.otherRole)).toBeNull();
  expect(toast).toHaveClass(
    "bottom-20",
    "left-4",
    "right-4",
    "min-[768px]:bottom-8",
    "min-[768px]:right-8",
    "min-[768px]:left-auto",
  );
  expect(toast.className).not.toMatch(/transition|animate|duration/u);
  expect(toast).not.toHaveAttribute("inert");
  expect(toast).not.toHaveAttribute("aria-hidden", "true");
  expect(toast).toHaveAttribute("data-motion");
  expect(toast).not.toHaveAttribute("data-motion", "leaving");
});

it("makes a leaving toast silent and inert and announces a new copy immediately", async () => {
  MotionGlobalConfig.skipAnimations = false;
  // Let Motion keep its own frame clock. Only the app's dwell timer needs to jump.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const { container } = draw(vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined));
  await copy("Copy period");
  const old = screen.getByRole("status");

  act(() => {
    vi.advanceTimersByTime(dwell);
  });
  expect(
    old,
    "The default-motion exit must retain the toast long enough to leave",
  ).toBeInTheDocument();
  checkLeaving(old);
  expect(container.querySelector('[role="status"], [role="alert"]')).toBeNull();

  await copy("Copy currency");
  const current = screen.getByRole("status");
  expect(current).toHaveTextContent("The currency is on your clipboard.");
  expect(current).not.toBe(old);
  expect(container.querySelectorAll('[role="status"], [role="alert"]')).toHaveLength(1);
  expect(container.querySelectorAll('[data-motion="leaving"]').length).toBeLessThanOrEqual(1);
  if (old.isConnected) checkLeaving(old);
});

it("uses one dwell timer, removes the toast in the expiry tick when skipped and clears on unmount", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const { container, unmount } = draw(
    vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined),
  );
  const before = vi.getTimerCount();

  await copy("Copy period");
  const toast = screen.getByRole("status");
  expect(vi.getTimerCount()).toBe(before + 1);
  act(() => {
    vi.advanceTimersByTime(dwell - 1);
  });
  expect(toast).toBeInTheDocument();
  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(toast).not.toBeInTheDocument();
  expect(screen.queryByRole("status")).toBeNull();
  expect(container.querySelector('[data-motion="leaving"]')).toBeNull();

  await copy("Copy currency");
  await copy("Copy period");
  expect(screen.getByRole("status")).toHaveTextContent("The period is on your clipboard.");
  expect(vi.getTimerCount()).toBe(before + 1);
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});
