import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TraceButton } from "./TraceControl";

afterEach(cleanup);

it("draws a limitation as an amber diamond with its count", () => {
  render(
    <TraceButton label="Show sources" status={{ state: "limitation", count: 2 }} open={vi.fn()} />,
  );
  const button = screen.getByRole("button", { name: "Sources · 2 limitations" });
  expect(button).toHaveAttribute("data-trace-state", "limitation");
  expect(button.querySelector('[data-shape="diamond"]')).toHaveClass("text-pastel-amber-ink");
  expect(button).toHaveTextContent("2");
});

it("draws a single gap as a red triangle with no count", () => {
  const { container } = render(
    <TraceButton label="Show sources" status={{ state: "gap", count: 1 }} open={vi.fn()} />,
  );
  expect(container.querySelector('[data-shape="triangle"]')).toHaveClass("text-pastel-red-ink");
  expect(container.querySelector("[data-count]")).toBeNull();
});

it("draws a note as a blue info glyph", () => {
  const { container } = render(
    <TraceButton label="Show sources" status={{ state: "note", count: 1 }} open={vi.fn()} />,
  );
  expect(container.querySelector('[data-shape="info"]')).toHaveClass("text-pastel-blue-ink");
});

it("draws a plain source as grey and keeps the label as its name", () => {
  const { container } = render(
    <TraceButton label="Show sources" status={{ state: "source", count: 0 }} open={vi.fn()} />,
  );
  expect(container.querySelector("[data-shape]")).toHaveClass("text-pastel-grey-ink");
  expect(screen.getByRole("button", { name: "Show sources" })).toBeInTheDocument();
});

it("has a 32 px target and respects reduced motion", () => {
  render(
    <TraceButton label="Show sources" status={{ state: "source", count: 0 }} open={vi.fn()} />,
  );
  const className = screen.getByRole("button").className;
  expect(className).toMatch(/\bsize-8\b|\bmin-h-8\b/);
  expect(className).toMatch(/motion-reduce:/);
});
