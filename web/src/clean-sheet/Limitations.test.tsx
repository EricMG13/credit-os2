import { useState } from "react";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CleanEmptyState, CleanErrorState, InlineLimitation } from "./Limitations";

afterEach(cleanup);
const START_ACTION = { label: "Start a run", href: "/start" };

describe("Limitations (OD-03)", () => {
  it("renders InlineLimitation and CleanEmptyState without hatched classes or inline styles", () => {
    const rendered = render(
      <div>
        <InlineLimitation tone="warning" label="Scope limit">
          Missing.
        </InlineLimitation>
        <CleanEmptyState
          title="No reports yet"
          description="Publish first."
          action={START_ACTION}
        />
      </div>,
    );
    const aside = screen.getByRole("complementary", { name: "Scope limit" });
    expect(aside).toHaveTextContent("Scope limit:");
    expect(aside.querySelector("svg")).not.toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "No reports yet" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", "/start");
    expect(rendered.container.querySelector(".gap-hatch, .withheld-stripes")).toBeNull();
    expect(rendered.container.querySelectorAll("[style]")).toHaveLength(0);
    expect(document.body).not.toHaveTextContent(/This page could not read/i);
  });

  it("exposes both heading level 2 and status roles when statusRole is set", () => {
    render(<CleanEmptyState title="No matches" description="Try" statusRole />);
    expect(screen.getByRole("heading", { level: 2, name: "No matches" })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("No matches");
  });

  it("places aria-live outside role=alert, locks rapid double-clicks, and restores focus", async () => {
    let resolveRetry!: () => void;
    const onRetry = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveRetry = resolve;
        }),
    );
    const rendered = render(<CleanErrorState title="Error" description="Try." onRetry={onRetry} />);
    const alert = screen.getByRole("alert");
    expect(alert.querySelector("svg")).not.toBeNull();
    expect(alert.querySelector('[aria-live="polite"]')).toBeNull();
    const liveRegion = rendered.container.querySelector('[aria-live="polite"]');
    expect(liveRegion).not.toBeNull();
    expect(alert.contains(liveRegion)).toBe(false);
    const retryButton = within(alert).getByRole("button", { name: "Try again" });
    retryButton.focus();
    fireEvent.click(retryButton);
    fireEvent.click(retryButton);
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(retryButton).toBeDisabled();
    expect(retryButton).toHaveAttribute("aria-busy", "true");
    expect(liveRegion).toHaveTextContent("Retrying…");
    await act(async () => {
      resolveRetry();
      await Promise.resolve();
    });
    expect(retryButton).not.toBeDisabled();
    expect(liveRegion).toHaveTextContent("");
    expect(retryButton).toHaveFocus();
  });

  it("logs and recovers cleanly when async onRetry rejects", async () => {
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const onRetry = vi.fn(() => Promise.reject(new Error("down")));
    render(<CleanErrorState title="Failed" description="Try." onRetry={onRetry} />);
    const retryButton = screen.getByRole("button", { name: "Try again" });
    await act(async () => {
      fireEvent.click(retryButton);
      await Promise.resolve();
    });
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(consoleErrorSpy).toHaveBeenCalled();
    expect(retryButton).not.toBeDisabled();
    consoleErrorSpy.mockRestore();
  });

  it("blocks synchronous double-clicks when controlled via isRetrying and restores focus on settle", () => {
    const onRetrySpy = vi.fn();
    let finishRetry!: () => void;
    function ControlledWrapper() {
      const [retrying, setRetrying] = useState(false);
      finishRetry = () => {
        setRetrying(false);
      };
      return (
        <CleanErrorState
          title="Error"
          description="Try."
          isRetrying={retrying}
          onRetry={() => {
            onRetrySpy();
            setRetrying(true);
          }}
        />
      );
    }
    render(<ControlledWrapper />);
    const button = screen.getByRole("button", { name: "Try again" });
    button.focus();
    act(() => {
      button.click();
      button.click();
    });
    expect(onRetrySpy).toHaveBeenCalledTimes(1);
    expect(button).toBeDisabled();
    act(() => {
      finishRetry();
    });
    expect(button).not.toBeDisabled();
    expect(button).toHaveFocus();
  });

  it("does not steal focus when user moved focus outside alert during retry", async () => {
    let settle!: () => void;
    render(
      <div>
        <CleanErrorState
          title="Error"
          description="Try."
          onRetry={() =>
            new Promise<void>((res) => {
              settle = res;
            })
          }
        />
        <button type="button">Other</button>
      </div>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    const other = screen.getByRole("button", { name: "Other" });
    other.focus();
    await act(async () => {
      settle();
      await Promise.resolve();
    });
    expect(other).toHaveFocus();
  });
});
