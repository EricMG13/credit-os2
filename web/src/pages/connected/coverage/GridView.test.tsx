import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { GridView, type Sort } from "./GridView";
import {
  allColumns,
  deltaBadgeProps,
  deltaOf,
  groupOf,
  rowsOf,
  type Column,
  type Reply,
} from "./model";
import { build, fact, NET, REVENUE } from "./replyFixture";

afterEach(cleanup);

function draw(data: Reply, ids: readonly string[], sort: Sort = null) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("the fixture holds no period group");
  const catalogue = allColumns(data);
  const columns = ids.map((id): Column => {
    const found = catalogue.find((column) => column.id === id);
    if (!found) throw new Error(`no column ${id}`);
    return found;
  });
  const onSort = vi.fn<(id: string) => void>();
  render(
    <GridView
      data={data}
      rows={rowsOf(data, group)}
      columns={columns}
      sort={sort}
      onSort={onSort}
      selected={null}
      onSelect={() => undefined}
    />,
  );
  return { onSort };
}

describe("deltaBadgeProps", () => {
  const delta = (field: string, label: string, unit: string, prior: string, now: string) => {
    const data = build(
      ["a"],
      [fact("a", field, prior, unit, "FY2023", null), fact("a", field, now, unit)],
    );
    const group = groupOf(data.periodGroups, null);
    const row = group ? rowsOf(data, group)[0] : undefined;
    const found = row ? deltaOf(row, data, field, label, "YoY") : null;
    if (!found) throw new Error("no delta");
    return found;
  };

  it("words a fall in net leverage as better, with the dash form of the text", () => {
    const props = deltaBadgeProps(NET, delta(NET, "net leverage", "x", "3.00", "2.25"));
    expect(props).toEqual({
      text: "–0.75x YoY",
      sign: -1,
      tone: "better",
      label: "fell 0.75x year on year, better",
    });
  });

  it("words a change of nothing as unchanged and flat, with no amount", () => {
    const props = deltaBadgeProps(NET, delta(NET, "net leverage", "x", "3.00", "3.00"));
    expect(props.sign).toBe(0);
    expect(props.tone).toBe("flat");
    expect(props.label).toBe("unchanged year on year");
  });

  it("gives a field tone() does not know the grey tone and no judging word", () => {
    const props = deltaBadgeProps(
      "cp-1/coverage-data/unknown",
      delta(REVENUE, "revenue", "US$m", "100", "120"),
    );
    expect(props.tone).toBe("none");
    expect(props.label).toBe("rose 20.0% year on year");
  });
});

describe("GridView", () => {
  it("passes the Issuer column's sort direction to the heading", () => {
    const data = build(["a", "b"], [fact("a", NET, "2", "x"), fact("b", NET, "3", "x")]);
    draw(data, ["issuer", `fact:${NET}`], { field: `fact:${NET}`, dir: "desc" });
    expect(screen.getByRole("columnheader", { name: "Net lev" })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    expect(screen.getByRole("columnheader", { name: "Issuer" })).toHaveAttribute(
      "aria-sort",
      "none",
    );
  });

  it("says why a figure is missing, in the cell, for a screen reader", () => {
    const data = build(["a", "b"], [fact("a", NET, "2", "x")]);
    draw(data, ["issuer", `fact:${NET}`]);
    const row = screen.getByRole("link", { name: "Issuer B" }).closest("tr") as HTMLElement;
    const cell = row.children[1];
    expect(cell?.textContent).toMatch(/^–/);
    expect(cell?.querySelector(".sr-only")?.textContent).toBeTruthy();
  });

  it("draws an issuer with no run as its name, not a link, and still offers its panel", () => {
    const data = build(["a"], [fact("a", NET, "2", "x")]);
    const [issuer] = data.issuers;
    if (!issuer) throw new Error("no issuer");
    issuer.runs = [];
    const group = groupOf(data.periodGroups, null);
    if (!group) throw new Error("no group");
    render(
      <GridView
        data={data}
        rows={rowsOf(data, group)}
        columns={allColumns(data).filter((column) => column.id === "issuer")}
        sort={null}
        onSort={() => undefined}
        selected={null}
        onSelect={() => undefined}
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "Open Issuer A panel" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer A panel" }));
  });
});
