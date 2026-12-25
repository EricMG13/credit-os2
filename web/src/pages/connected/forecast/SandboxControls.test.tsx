import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ForecastHeader } from "../report/ForecastHeader";
import { SandboxControls } from "./SandboxControls";
import type { SandboxControlsProps } from "./SandboxControls";

const BASELINE = "Published Baseline (Locked)";
const SANDBOX = "Analyst Sandbox (Editable)";
const RESET = "Reset to Baseline";
const SNAPSHOT = "Open Snapshot";

afterEach(cleanup);

function ForecastHarness({
  onReset,
  onSaveToDeliverable,
}: Pick<SandboxControlsProps, "onReset"> & { onSaveToDeliverable?: () => void }) {
  const [mode, setMode] = useState<SandboxControlsProps["mode"]>("baseline");
  const [dirty, setDirty] = useState(true);
  return (
    <SandboxControls
      mode={mode}
      dirty={dirty}
      onModeChange={setMode}
      onReset={() => {
        setDirty(false);
        onReset();
      }}
      {...{ onOpenSnapshot: onSaveToDeliverable }}
    />
  );
}

it("switches between the locked baseline and editable sandbox without discarding edits", () => {
  const onReset = vi.fn();
  render(<ForecastHarness onReset={onReset} />);
  const mode = within(screen.getByRole("group", { name: "Forecast mode" }));
  const baseline = mode.getByRole("button", { name: BASELINE });
  const sandbox = mode.getByRole("button", { name: SANDBOX });
  expect(baseline).toHaveAttribute("aria-pressed", "true");
  expect(sandbox).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByText("The published forecast is read only.")).toBeVisible();
  expect(screen.getByRole("button", { name: RESET })).toBeDisabled();

  fireEvent.click(sandbox);
  expect(sandbox).toHaveAttribute("aria-pressed", "true");
  expect(baseline).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("status")).toHaveTextContent("Unsaved sandbox edits");
  const snapshot = screen.getByRole("button", { name: SNAPSHOT, exact: true });
  expect(snapshot).toBeDisabled();
  expect(snapshot).not.toHaveAccessibleDescription(/save|transfer/i);
  fireEvent.click(screen.getByRole("button", { name: RESET }));

  fireEvent.click(baseline);
  expect(screen.queryByRole("button", { name: "Confirm reset" })).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: RESET })).toBeDisabled();
  fireEvent.click(sandbox);
  expect(screen.getByRole("status")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Confirm reset" })).toBeNull();
  expect(onReset).not.toHaveBeenCalled();
});

it("requires confirmation to reset and opens the Snapshot separately", () => {
  const onReset = vi.fn();
  const onSaveToDeliverable = vi.fn();
  render(<ForecastHarness onReset={onReset} onSaveToDeliverable={onSaveToDeliverable} />);
  const sandbox = screen.getByRole("button", { name: SANDBOX });
  fireEvent.click(sandbox);
  fireEvent.click(screen.getByRole("button", { name: SNAPSHOT }));
  expect(onSaveToDeliverable).toHaveBeenCalledTimes(1);

  const reset = screen.getByRole("button", { name: RESET });
  fireEvent.click(reset);
  expect(reset).toHaveAttribute("aria-expanded", "true");
  expect(onReset).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(reset).toHaveFocus();
  expect(reset).toHaveAttribute("aria-expanded", "false");
  expect(onReset).not.toHaveBeenCalled();

  fireEvent.click(reset);
  fireEvent.click(screen.getByRole("button", { name: "Confirm reset" }));
  expect(onReset).toHaveBeenCalledTimes(1);
  expect(onSaveToDeliverable).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.queryByRole("button", { name: RESET })).toBeNull();
  expect(sandbox).toHaveFocus();
});

it("uses theme-aware ink for the enabled Snapshot button", () => {
  const onSaveToDeliverable = vi.fn();
  render(<ForecastHarness onReset={vi.fn()} onSaveToDeliverable={onSaveToDeliverable} />);

  fireEvent.click(screen.getByRole("button", { name: SANDBOX }));
  const save = screen.getByRole("button", { name: SNAPSHOT });

  expect(save).toBeEnabled();
  expect(save).toHaveClass("enabled:text-pastel-blue-ink");
  expect(save).not.toHaveClass("enabled:text-action");
});

it("adds Forecast mode controls only when the header receives them", () => {
  const header = {
    run: { folder: "north", issuer: "Northbridge", forecastWithheld: "Withheld" } as PublishedRun,
    view: {
      entries: [],
      modules: [],
      models: [],
      lead: undefined,
      catalogue: undefined,
    } satisfies ReportView,
    preview: false,
    handoff: undefined,
    cases: [],
    current: undefined,
    onSelect: vi.fn(),
    basis: [],
    hasModel: false,
  };
  const { container, rerender } = render(<ForecastHeader {...header} />);
  const original = container.innerHTML;
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  expect(tile.queryByRole("group", { name: "Forecast mode" })).toBeNull();

  const onModeChange = vi.fn();
  rerender(
    <ForecastHeader
      {...header}
      sandboxControls={{ mode: "baseline", dirty: false, onModeChange, onReset: vi.fn() }}
    />,
  );
  fireEvent.click(tile.getByRole("button", { name: SANDBOX }));
  expect(onModeChange).toHaveBeenCalledWith("sandbox");

  rerender(<ForecastHeader {...header} />);
  expect(container.innerHTML).toBe(original);
});
