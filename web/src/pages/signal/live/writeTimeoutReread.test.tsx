// A write that times out may still have landed: the page reads the snapshot once more before it
// gives the refusal, so what it draws is the service's, not a guess (SIGNAL-Q-021).
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { content, never, serve, showLive } from "./test-helpers";
import { TIMEOUT_MS } from "./service";

const CORVANE = "Corvane Packaging to close two plants as volumes fall";

describe("a write that never answers", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("reads the snapshot once more after the timeout, and still says it did not answer", async () => {
    vi.useFakeTimers();
    const service = serve();
    service.replies.set("POST /signal/api/stories/1/save", never);
    showLive();
    await act(() => vi.advanceTimersByTimeAsync(0));
    const readsBefore = service.reads();
    fireEvent.click(content().getByRole("button", { name: new RegExp(`^Saved?: ${CORVANE}`) }));
    await act(() => vi.advanceTimersByTimeAsync(TIMEOUT_MS - 1));
    expect(service.reads()).toBe(readsBefore);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(service.reads()).toBe(readsBefore + 1);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Signal did not answer in time. Try again.",
    );
  });
});
