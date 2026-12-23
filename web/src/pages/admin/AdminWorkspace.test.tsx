import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AdminConsole } from "../../clean-sheet/AdminConsole";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("opens the live console on Overview and loads each Admin section on selection", async () => {
  const fetchContext = vi.fn<typeof fetch>().mockImplementation(() =>
    Promise.resolve(
      Response.json({
        run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
        identity: { issuer_name: "", issuer_id: "" },
        copilot_models: { gpt: ["balanced"] },
      }),
    ),
  );
  vi.stubGlobal("fetch", fetchContext);
  render(<AdminConsole mode="live" readOnly={false} signIn={false} signal={false} />);

  const list = within(screen.getByRole("tablist", { name: "Admin sections" }));
  const overview = list.getByRole("tab", { name: "Overview", selected: true });
  const panel = screen.getByRole("tabpanel", { name: "Overview" });
  expect(overview).toHaveAttribute("aria-controls", panel.id);
  expect(await within(panel).findByText("balanced")).toBeVisible();
  expect(within(panel).getByRole("heading", { name: "Configured pathways" })).toBeVisible();

  const controls = list.getByRole("tab", { name: "Controls" });
  act(() => {
    overview.focus();
    fireEvent.keyDown(overview, { key: "ArrowRight", code: "ArrowRight" });
  });
  expect(controls).toHaveFocus();
  expect(overview).toHaveAttribute("aria-selected", "true");
  fireEvent.keyDown(controls, { key: "Enter", code: "Enter" });
  fireEvent.keyUp(controls, { key: "Enter", code: "Enter" });
  const controlsPanel = screen.getByRole("tabpanel", { name: "Controls" });
  expect(panel).toBeInTheDocument();
  expect(panel).toHaveAttribute("inert");
  expect(panel).toHaveClass("hidden");
  const hideUsd = await within(controlsPanel).findByRole("checkbox", { name: "Hide USD" });
  expect(hideUsd).toBeChecked();
  expect(hideUsd).toBeDisabled();
  expect(within(controlsPanel).queryByRole("table")).toBeNull();

  for (const [name, heading] of [
    ["Analytics", "Operations and quality analytics"],
    ["Users", "Users and governance"],
    ["Data", "Data and sources"],
    ["Maintenance", "Maintenance"],
  ] as const) {
    const tab = list.getByRole("tab", { name });
    fireEvent.click(tab);
    const section = screen.getByRole("tabpanel", { name });
    expect(tab).toHaveAttribute("aria-selected", "true");
    expect(tab).toHaveAttribute("aria-controls", section.id);
    expect(await within(section).findByRole("heading", { name: heading })).toBeVisible();
  }

  fireEvent.click(overview);
  expect(screen.getByRole("tabpanel", { name: "Overview" })).toBe(panel);
  expect(await screen.findByText("balanced")).toBeVisible();
  expect(fetchContext).toHaveBeenCalledTimes(1);
});
