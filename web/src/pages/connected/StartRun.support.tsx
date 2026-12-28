/** Test setup shared by the StartRun answer-key tests. */
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

/** Registers scrollIntoView in jsdom and, after each test, a clean page with no stubs left. */
export function setUpStartRunPage() {
  Element.prototype.scrollIntoView = vi.fn();
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });
}
