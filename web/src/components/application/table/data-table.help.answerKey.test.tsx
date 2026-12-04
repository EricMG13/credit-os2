import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";
import type { DataTableColumn } from "./data-table";

afterEach(cleanup);

type Row = { id: string; name: string; lev: string | null };
type HelpColumn = DataTableColumn<Row> & { help?: string };

const rows: Row[] = [
  { id: "a", name: "Issuer A", lev: "3.1x" },
  { id: "b", name: "Issuer B", lev: null },
];
const HELP = "Net debt over EBITDA, as the module writes it.";
// Controller amendment (C-S2-Q5): a sortable helped heading keeps react-aria's own description
// ("sortable column", en-US) first, then one space, then the help; a non-sortable one is the help only.
const SORTABLE_HELP = `sortable column ${HELP}`;
const nameColumn: HelpColumn = { key: "name", header: "Issuer", cell: (r: Row) => r.name };
const levColumn: HelpColumn = {
  key: "lev",
  header: "Net leverage",
  help: HELP,
  sortable: true,
  cell: (r: Row) => r.lev,
};

function draw(columns: readonly HelpColumn[], onSortChange = vi.fn()) {
  render(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={rows}
      columns={columns}
      sort={null}
      onSortChange={onSortChange}
    />,
  );
  return onSortChange;
}

it("describes a sortable heading by its help, keeps its name, and has no inner control", () => {
  draw([nameColumn, levColumn]);
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  expect(header).toHaveAccessibleDescription(SORTABLE_HELP);
  const inner = Array.from(header.querySelectorAll("button, a[href], input, [tabindex]")).filter(
    (el) => el !== header,
  );
  expect(inner).toHaveLength(0);
});

it("shows the help as a tooltip when the heading is hovered", async () => {
  draw([nameColumn, levColumn]);
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  await act(async () => {
    // Controller amendment: a browser sends pointermove before pointerenter, which sets
    // react-aria's pointer modality; without it no react-aria hover opens in jsdom.
    fireEvent.pointerMove(header, { pointerType: "mouse" });
    fireEvent.pointerEnter(header, { pointerType: "mouse" });
    fireEvent.mouseEnter(header);
    fireEvent.mouseMove(header);
    await Promise.resolve();
  });
  expect(await screen.findByRole("tooltip")).toHaveTextContent(HELP);
});

it("sorts from the keyboard on the heading (Enter, react-aria's usePress path)", () => {
  const onSortChange = draw([nameColumn, levColumn]);
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  act(() => {
    header.focus();
  });
  fireEvent.keyDown(header, { key: "Enter" });
  fireEvent.keyUp(header, { key: "Enter" });
  expect(onSortChange).toHaveBeenLastCalledWith({ column: "lev", direction: "ascending" });
});

it("leaves a heading without help with no description and no aria-describedby", () => {
  draw([nameColumn, levColumn]);
  const header = screen.getByRole("columnheader", { name: "Issuer" });
  expect(header).toHaveAccessibleDescription("");
  expect(header).not.toHaveAttribute("aria-describedby");
});

it("keeps a numeric heading end-aligned and its name exact when it has help", () => {
  draw([nameColumn, { ...levColumn, numeric: true }]);
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  expect(header).toHaveAccessibleDescription(SORTABLE_HELP);
  expect(header.querySelector(".justify-end")).not.toBeNull();
});

it("does not ask for a sort when a non-sortable heading with help is pressed", () => {
  const onSortChange = draw([nameColumn, { ...levColumn, sortable: false }]);
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  expect(header).toHaveAccessibleDescription(HELP);
  fireEvent.click(header);
  fireEvent.keyDown(header, { key: "Enter" });
  expect(onSortChange).not.toHaveBeenCalled();
});
