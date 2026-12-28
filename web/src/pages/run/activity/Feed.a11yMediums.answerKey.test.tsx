// Answer key M5 of the 2026-12-19 a11y Mediums (spec v2): the compact feed announces new events
// through a log wrapped around the newest-events list; the earlier-events list stays outside it.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ActivityLine } from "../slice-activity";
import { Feed } from "./Feed";

afterEach(cleanup);

const line = (n: number): ActivityLine => ({
  who: `Module ${String(n)}`,
  time: "10:00 UTC",
  text: `Event ${String(n)} happened`,
  state: "Running",
});

// Ten events: the compact feed shows the newest eight and discloses the other two.
const TEN = Array.from({ length: 10 }, (_, i) => line(i + 1));

describe("M5 feed log region", () => {
  it("M5 compact: the newest ul is inside an element with role=log and keeps list semantics", () => {
    const { container } = render(<Feed lines={TEN} compact />);
    const log = screen.getByRole("log");
    const newest = container.querySelector("ul");
    expect(newest).not.toBeNull();
    expect(newest?.closest('[role="log"]')).toBe(log);
    expect(within(log).getAllByRole("listitem")).toHaveLength(8);
    expect(within(log).getByRole("list")).toBe(newest);
  });

  it("M5 compact: the Earlier events list is not inside the log", () => {
    const { container } = render(<Feed lines={TEN} compact />);
    const earlier = container.querySelector("details ul");
    expect(earlier).not.toBeNull();
    expect(earlier?.closest('[role="log"]')).toBeNull();
    expect(screen.getAllByRole("log")).toHaveLength(1);
    expect(screen.getByRole("log")).not.toContainElement(earlier as HTMLElement);
  });

  it("M5 the non-compact feed has no role=log", () => {
    render(<Feed lines={TEN} />);
    expect(screen.queryByRole("log")).toBeNull();
  });
});
