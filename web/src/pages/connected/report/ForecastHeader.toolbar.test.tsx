import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ForecastHeader } from "./ForecastHeader";

afterEach(cleanup);

const view = {
  entries: [],
  modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: [] }],
  models: [],
} as unknown as ReportView;

function header(cases: { name: string; rawGroup: string; hatched: boolean }[]) {
  return render(
    <ForecastHeader
      run={{ folder: "c", issuer: "Northbridge" } as PublishedRun}
      view={view}
      preview={false}
      handoff={undefined}
      cases={cases}
      current={cases[0]?.name}
      onSelect={vi.fn()}
      basis={[]}
      hasModel
    />,
  );
}

it("keeps Open module in the toolbar when there is one case and no chips", () => {
  header([{ name: "Base", rawGroup: "Base", hatched: false }]);
  const bar = within(screen.getByRole("toolbar", { name: "Forecast controls" }));
  expect(bar.getByRole("link", { name: "Open module" })).toBeInTheDocument();
  expect(bar.queryByRole("radiogroup")).toBeNull();
});

it("keeps every control in the normal tab order: one tab stop for the selected chip", () => {
  header([
    { name: "Base", rawGroup: "Base", hatched: false },
    { name: "Downside", rawGroup: "Downside", hatched: false },
  ]);
  expect(screen.getByRole("radio", { name: "Base" })).toHaveAttribute("tabindex", "0");
  expect(screen.getByRole("radio", { name: "Downside" })).toHaveAttribute("tabindex", "-1");
});
