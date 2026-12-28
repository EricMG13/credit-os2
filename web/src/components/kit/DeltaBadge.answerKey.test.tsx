import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DeltaBadge } from "./DeltaBadge";

afterEach(cleanup);

it("draws a better fall as a green badge with a down arrow and an accessible name", () => {
  const { container } = render(
    <DeltaBadge
      text="–0.95x YoY"
      sign={-1}
      tone="better"
      label="fell 0.95x year on year, better"
    />,
  );
  expect(screen.getByText("–0.95x YoY")).toBeInTheDocument();
  const root = container.querySelector('[data-tone="better"]');
  expect(root).toHaveClass("bg-pastel-green-fill", "text-pastel-green-ink");
  expect(root?.querySelector('[data-arrow="down"]')).not.toBeNull();
  expect(screen.getByLabelText("fell 0.95x year on year, better")).toBeInTheDocument();
});

it("draws a better rise with an up arrow", () => {
  const { container } = render(
    <DeltaBadge text="+0.80x YoY" sign={1} tone="better" label="rose 0.80x year on year, better" />,
  );
  const root = container.querySelector('[data-tone="better"]');
  expect(root).toHaveClass("bg-pastel-green-fill", "text-pastel-green-ink");
  expect(root?.querySelector('[data-arrow="up"]')).not.toBeNull();
});

it("draws a worse fall as a red badge", () => {
  const { container } = render(
    <DeltaBadge text="–11.1% YoY" sign={-1} tone="worse" label="fell 11.1% year on year, worse" />,
  );
  const root = container.querySelector('[data-tone="worse"]');
  expect(root).toHaveClass("bg-pastel-red-fill", "text-pastel-red-ink");
  expect(root?.querySelector('[data-arrow="down"]')).not.toBeNull();
});

it("draws a change with no good or bad reading as grey", () => {
  const { container } = render(
    <DeltaBadge text="–8.3% YoY" sign={-1} tone="none" label="fell 8.3% year on year" />,
  );
  const root = container.querySelector('[data-tone="none"]');
  expect(root).toHaveClass("bg-pastel-grey-fill", "text-pastel-grey-ink");
  expect(root?.querySelector('[data-arrow="down"]')).not.toBeNull();
});

it("draws a flat change as grey with no arrow", () => {
  const { container } = render(
    <DeltaBadge text="0.00x YoY" sign={0} tone="flat" label="unchanged year on year" />,
  );
  const root = container.querySelector('[data-tone="flat"]');
  expect(root).toHaveClass("bg-pastel-grey-fill", "text-pastel-grey-ink");
  expect(container.querySelector("[data-arrow]")).toBeNull();
});

it("draws the text exactly as given and keeps the label as the accessible name only", () => {
  render(
    <DeltaBadge
      text="+150bps YoY"
      sign={1}
      tone="better"
      label="rose 150bps year on year, better"
    />,
  );
  expect(screen.getByText("+150bps YoY")).toBeInTheDocument();
  expect(screen.queryByText("+150")).toBeNull();
  expect(screen.queryByText(/better|worse|up,|down,/i)).toBeNull();
});
