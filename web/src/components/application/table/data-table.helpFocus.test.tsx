import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable } from "./data-table";

afterEach(cleanup);

it("opens the help tooltip when the heading takes keyboard focus", async () => {
  render(
    <DataTable
      rowId={(r: { id: string }) => r.id}
      label="Results"
      rows={[{ id: "a" }]}
      columns={[
        { key: "k", header: "Net leverage", help: "Net debt over EBITDA.", cell: () => "x" },
      ]}
    />,
  );
  const header = screen.getByRole("columnheader", { name: "Net leverage" });
  await act(async () => {
    header.focus();
    await Promise.resolve();
  });
  expect(await screen.findByRole("tooltip")).toHaveTextContent("Net debt over EBITDA.");
});

it("puts no developer note into the header row", () => {
  render(
    <DataTable
      rowId={(r: { id: string }) => r.id}
      label="Results"
      rows={[{ id: "a" }]}
      columns={[
        { key: "k", header: "Net leverage", help: "Net debt over EBITDA.", cell: () => "x" },
      ]}
    />,
  );
  const text = screen
    .getByRole("columnheader", { name: "Net leverage" })
    .closest("tr")?.textContent;
  expect(text).not.toContain("Known dev warning");
  expect(text).not.toContain("Focusable");
  expect(text).toBe("Net debt over EBITDA.Net leverage");
});
