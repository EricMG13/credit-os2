import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenerLens } from "./ScreenerLens";
import type { QueryRow, SortSpec } from "./workbenchTypes";

afterEach(cleanup);

const NAME = "Northbridge Holdings";
const FOLDER = "northbridge-2026-11-30-full";
const props = {
  sort: [{ field: "issuer.name", dir: "asc" }] satisfies SortSpec[],
  columns: null,
  onModeChange: () => {},
  onViewStateChange: () => {},
};
const draw = (rows: QueryRow[], mode: "issuers" | "instruments" = "issuers") => {
  const onIssuer = vi.fn();
  render(
    <ScreenerLens
      {...props}
      mode={mode}
      rows={rows}
      totalCount={rows.length}
      onIssuer={onIssuer}
    />,
  );
  return onIssuer;
};
const base: QueryRow = {
  key: "nb",
  issuerKey: "nb",
  name: NAME,
  runSector: "Industrials",
  runFolder: FOLDER,
};

it("AK-X3: the name links to the report and the click does not open the drawer", () => {
  const onIssuer = draw([base]);
  const link = screen.getByRole("link", { name: NAME });
  expect(link).toHaveAttribute("href", `/report/${FOLDER}`);
  fireEvent.click(link);
  expect(onIssuer).not.toHaveBeenCalled();
});

it("AK-X4: a click on the row's Sector cell opens the drawer for that issuer", () => {
  const onIssuer = draw([base]);
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  expect(onIssuer).toHaveBeenCalledTimes(1);
  expect(onIssuer.mock.calls[0]?.[0]).toBe("nb");
});

it("AK-X5: the details button is reachable by name and opens the drawer", () => {
  const onIssuer = draw([base]);
  const button = screen.getByRole("button", { name: `Open details for ${NAME}` });
  fireEvent.click(button);
  expect(onIssuer).toHaveBeenCalledTimes(1);
  expect(onIssuer.mock.calls[0]?.[0]).toBe("nb");
});

it("AK-X6: with no report the name is text plus No report yet and the row still opens the drawer", () => {
  const onIssuer = draw([{ ...base, runFolder: undefined }]);
  expect(screen.queryByRole("link", { name: NAME })).toBeNull();
  const cell = screen.getByText(NAME).closest('[role="cell"]'); // D645
  expect(cell).not.toBeNull();
  expect(within(cell as HTMLElement).getByText("No report yet")).toBeVisible();
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  expect(onIssuer).toHaveBeenCalledTimes(1);
});

it("AK-X8: in instruments mode two tranches of one issuer link to the same report", () => {
  draw(
    [
      { ...base, key: "nb-gbp", currency: "GBP" },
      { ...base, key: "nb-usd", currency: "USD" },
    ],
    "instruments",
  );
  const links = screen.getAllByRole("link", { name: NAME });
  expect(links.map((l) => l.getAttribute("href"))).toEqual([
    `/report/${FOLDER}`,
    `/report/${FOLDER}`,
  ]);
});

it("AK-L2: a row click with text selected does not open the drawer", () => {
  const onIssuer = draw([base]);
  const sel = vi.spyOn(window, "getSelection").mockReturnValue({
    toString: () => "Industrials",
  } as unknown as Selection);
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  sel.mockRestore();
  expect(onIssuer).not.toHaveBeenCalled();
});
