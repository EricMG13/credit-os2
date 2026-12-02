import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { GridView, type Sort } from "./GridView";
import { allColumns, deltaTone, deltaOf, groupOf, rowsOf, type Column, type Reply } from "./model";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import {
  build,
  CASH,
  CORTAAR_RV,
  fact,
  instrument,
  NET,
  REVENUE,
  sectorEntry,
} from "./replyFixture";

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

describe("the grid badge (deltaBadgeProps with deltaTone)", () => {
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

  const badgeOf = (field: string, found: ReturnType<typeof delta>) =>
    deltaBadgeProps({ text: found.text, sign: found.sign, tone: deltaTone(field, found) });

  it("words a fall in net leverage as better, with the dash form of the text", () => {
    const props = badgeOf(NET, delta(NET, "net leverage", "x", "3.00", "2.25"));
    expect(props).toEqual({
      text: "–0.75x YoY",
      sign: -1,
      tone: "better",
      label: "fell 0.75x year on year, better",
    });
  });

  it("words a change of nothing as unchanged and flat, with no amount", () => {
    const props = badgeOf(NET, delta(NET, "net leverage", "x", "3.00", "3.00"));
    expect(props.sign).toBe(0);
    expect(props.tone).toBe("flat");
    expect(props.label).toBe("was unchanged, 0.00x year on year");
  });

  it("draws a negative figure in the computed-from sentence in parentheses, as grid text", () => {
    const found = delta(NET, "net leverage", "x", "-2.00", "1.00");
    expect(found.computedFrom).toBe("computed from FY24 1.00x and FY23 (2.00x)");
  });

  it("gives a field tone() does not know the grey tone and no judging word", () => {
    const props = badgeOf(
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
    const onSelect = vi.fn<(issuer: string) => void>();
    render(
      <GridView
        data={data}
        rows={rowsOf(data, group)}
        columns={allColumns(data).filter((column) => column.id === "issuer")}
        sort={null}
        onSort={() => undefined}
        selected={null}
        onSelect={onSelect}
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "Open Issuer A panel" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer A panel" }));
    expect(onSelect).toHaveBeenCalledWith("a");
  });

  it("gives the issuer link a 32 px square target", () => {
    const data = build(["a"], [fact("a", NET, "2", "x")]);
    draw(data, ["issuer"]);
    const link = screen.getByRole("link", { name: "Issuer A" });
    expect(link).toHaveClass("min-h-8");
    expect(link).toHaveClass("min-w-8");
  });

  it("never wraps an agency cell: its wrapper forces the mark to one line", () => {
    const data = build(["a"], [fact("a", NET, "2", "x")], {
      ratings: {
        a: {
          composite: "BB",
          bucket: "BB",
          source: "market",
          instrument: null,
          unmapped: [],
          agencies: [{ agency: "Moody's", rating: "Ba2", date: "2024-09-30" }],
        },
      },
    });
    draw(data, ["issuer", "agency:moodys"]);
    const wrapper = screen.getByText("Ba2").closest("td")?.firstElementChild;
    expect(wrapper).toHaveClass("whitespace-nowrap");
    expect(wrapper).toHaveClass("[&>span]:flex-nowrap");
  });

  it("never wraps a plain-text cell (a text fact, an empty news cell)", () => {
    const data = build(["a"], [fact("a", "cp-1/coverage-data/note", "500 USD", "")], {
      extraFields: [
        {
          id: "cp-1/coverage-data/note",
          module: "CP-1",
          group: "Coverage data",
          label: "note",
          kind: "text",
          series: "period",
        },
      ],
    });
    draw(data, ["issuer", "fact:cp-1/coverage-data/note", "news"]);
    const row = screen.getByRole("link", { name: "Issuer A" }).closest("tr") as HTMLElement;
    for (const at of [1, 2]) {
      const inner = row.children[at]?.firstElementChild;
      expect(inner?.tagName).toBe("SPAN");
      expect(inner).toHaveClass("whitespace-nowrap");
    }
    expect(row.children[1]).toHaveTextContent("500 USD");
  });

  it("keeps every body cell but the issuer's on one line, whatever the drawn figure holds", () => {
    const data = build(
      ["a"],
      [
        fact("a", NET, "2", "x"),
        fact("a", REVENUE, "5", "CHF millions"),
        fact("a", CASH, "7", "widgets"),
      ],
    );
    const ids = allColumns(data).map((column) => column.id);
    draw(data, ids);
    const row = screen.getByRole("link", { name: "Issuer A" }).closest("tr") as HTMLElement;
    expect(row.children.length).toBe(ids.length);
    expect(row).toHaveTextContent("CHF 5m");
    ids.forEach((id, at) => {
      if (id === "issuer") return;
      const cell = row.children[at] as HTMLElement;
      const inside = cell.firstElementChild;
      expect(inside, `column ${id} has content in an element`).not.toBeNull();
      expect(inside, `column ${id} does not wrap`).toHaveClass("whitespace-nowrap");
    });
  });

  it("draws the dash for a text fact whose written value is empty (missing is never blank)", () => {
    const note = "cp-1/coverage-data/note";
    const data = build(["a"], [fact("a", note, "", "")], {
      extraFields: [
        {
          id: note,
          module: "CP-1",
          group: "Coverage data",
          label: "note",
          kind: "text",
          series: "period",
        },
      ],
    });
    draw(data, ["issuer", `fact:${note}`]);
    const row = screen.getByRole("link", { name: "Issuer A" }).closest("tr") as HTMLElement;
    expect(row.children[1]?.textContent.trim()).toMatch(/^–/);
  });
});

// S6-B7 B7-H1: a gap cell draws a dash and a 32 px trace control. A 32 px row leaves a 24 px content box
// (4 px cell padding), so the gap's own box takes `-my-1` as the issuer cell does; without it the row grew to 40 px.
// jsdom has no layout, so the classes are asserted; K1-B item 2 measures the row at three widths.
describe("a missing liquidity cell fits a 32 px row", () => {
  it("the gap box cancels the cell padding and keeps both the dash and the trace control", () => {
    draw(build(["a"], [fact("a", NET, "2.00", "x")]), ["issuer", "liquidity"]);
    const gap = screen.getByText("Value not available").parentElement;
    expect(gap?.className.split(/\s+/u)).toContain("-my-1");
    expect(gap?.textContent).toContain("–");
    expect(
      within(gap as HTMLElement).getByRole("button", { name: /Sources · 1 gap/u }),
    ).toBeTruthy();
  });
});

describe("the OpenFIGI control fits a 32 px row (3.5 rule 6, D1)", () => {
  it("its box cancels the cell padding and is centred, not baseline-aligned, in the 3Y DM span", () => {
    draw(
      build(["a"], [], {
        instruments: [
          instrument("a", 1, {
            rv: CORTAAR_RV,
            dm: { text: "418", unit: "bps" },
            figi: { flags: ["name differs"], failure: null },
          }),
        ],
        rv: { sectors: { a: sectorEntry() } },
      }),
      ["issuer", "mkt:dm"],
    );
    const box = screen.getByRole("button", { name: "Sources · 1 limitation" })
      .parentElement as HTMLElement;
    expect(box.className.split(/\s+/u)).toEqual(expect.arrayContaining(["-my-1.5", "self-center"]));
    expect(box.parentElement?.className.split(/\s+/u)).toContain("items-baseline");
  });
});
