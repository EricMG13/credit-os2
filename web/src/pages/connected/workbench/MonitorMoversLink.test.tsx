import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MonitorMoversCard } from "./MonitorMoversCard";
import type { QueryRow } from "./workbenchTypes";

afterEach(cleanup);

const NAME = "Northbridge Holdings";
const FOLDER = "northbridge-2026-11-30-full";
const row: QueryRow = {
  key: "nb",
  issuerKey: "nb",
  name: NAME,
  runFolder: FOLDER,
  runState: "Delivered",
  rv: { Δ1W: "1.5", Δ1M: "-2.5", ΔYTD: "0.5" },
};

function draw(rows: QueryRow[]) {
  const onIssuer = vi.fn();
  render(<MonitorMoversCard rows={rows} rvLoaded fullWidth onIssuer={onIssuer} />);
  return onIssuer;
}

it("AK-C-M2: the Movers issuer name links to the report and does not open the inspector", () => {
  const onIssuer = draw([row]);
  const link = screen.getByRole("link", { name: NAME });
  expect(link).toHaveAttribute("href", `/report/${FOLDER}`);
  fireEvent.click(link);
  expect(onIssuer).not.toHaveBeenCalled();
});

it("AK-C-M2: the Movers details button opens the inspector for that issuer", () => {
  const onIssuer = draw([row]);
  const rowheader = within(screen.getByRole("rowheader"));
  fireEvent.click(rowheader.getByRole("button", { name: `Open details for ${NAME}` }));
  expect(onIssuer).toHaveBeenCalledTimes(1);
  expect(onIssuer.mock.calls[0]?.[0]).toBe("nb");
});

it("AK-C-M2: with no report the Movers name is text plus No report yet", () => {
  draw([{ ...row, runFolder: null }]);
  expect(screen.queryByRole("link", { name: NAME })).toBeNull();
  expect(screen.getByText("No report yet")).toBeVisible();
});

it("publishes the original change with distinct report and inspector entry points", () => {
  const onIssuer = draw([
    {
      ...row,
      runAsOf: "2026-11-15",
      runChanges: { bottomLine: "Reported leverage fell." },
      storedDeltas: { dmSinceAsOf: "18" },
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Published Run Changes" }));
  const table = within(screen.getByRole("table", { name: "Published Run Changes" }));
  expect(table.getByText("Reported leverage fell.")).toBeVisible();
  expect(table.getByText("18bps (2026-11-15)")).toBeVisible();
  expect(table.getByRole("link", { name: NAME })).toHaveAttribute("href", `/report/${FOLDER}`);
  fireEvent.click(table.getByRole("button", { name: `Open details for ${NAME}` }));
  expect(onIssuer).toHaveBeenCalledWith("nb", expect.anything());
});
