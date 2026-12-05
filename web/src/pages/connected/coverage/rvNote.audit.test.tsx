// S12.2 (E-CV-11): target from SPEC-targets.md CV-010. Written from the Target text, not the code.
import { act, cleanup, render, screen } from "@testing-library/react";
import { GridView } from "./GridView";
import { allColumns, rowsOf, type Column, type Reply } from "./model";
import { COVERAGE_COLUMNS } from "../coverageBento/columnChooser";
import { build, fact, NET } from "./replyFixture";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const NEWEST = "FY/2024-Q3";
const OLDER = "FY/2024-Q2";
const older = {
  id: OLDER,
  kind: "FY",
  year: 2024,
  quarter: 2,
  label: "FY · Q2-24 (2 issuers)",
  issuerCount: 2,
  members: [
    { issuer: "a", name: "Issuer A", period: "FY2024", end: "2024-06-30" },
    { issuer: "b", name: "Issuer B", period: "FY2024", end: "2024-06-30" },
  ],
};
const data = (): Reply => {
  const base = build(["a", "b"], [fact("a", NET, "6.53", "x")], {
    rv: { readAt: "2026-12-04T09:30:00+00:00" },
  });
  const groups = base.periodGroups;
  if (!groups) throw new Error("fixture has no groups");
  return { ...base, periodGroups: { ...groups, groups: [...groups.groups, older] } };
};

const INERT = { sort: null, onSort: vi.fn(), selected: null, onSelect: vi.fn() };

function draw(reply: Reply, chosen: string, ids: readonly string[]) {
  const group = reply.periodGroups?.groups.find((item) => item.id === chosen);
  if (!group) throw new Error("no such group");
  const columns = allColumns(reply).filter((column: Column) => ids.includes(column.id));
  render(<GridView data={reply} rows={rowsOf(reply, group)} columns={columns} {...INERT} />);
}
const IDS = ["issuer", "mkt:dm", "mkt:yield", "rv:delta-1m", "fact:" + NET] as const;
const NOTE = "RV book, read 09:30 UTC; not of FY · Q2-24 (2 issuers)";

describe("E-CV-11 RV-book header note on an older period group", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-04T15:00:00+00:00"));
  });

  const described = (name: string) => screen.getByRole("columnheader", { name });
  const settle = () =>
    act(async () => {
      await Promise.resolve();
    });

  it("each RV-book column header carries the note when the group is not the newest", async () => {
    draw(data(), OLDER, IDS);
    await settle();
    for (const name of ["3Y DM", "YTM", "Δ 1M"]) {
      expect(described(name), name).toHaveAccessibleDescription(expect.stringContaining(NOTE));
    }
    for (const name of ["Issuer", "Net lev"]) {
      expect(described(name), name).not.toHaveAccessibleDescription(/RV book, read/);
    }
  });

  it("with the newest group chosen there is no such note", async () => {
    draw(data(), NEWEST, IDS);
    await settle();
    for (const name of ["3Y DM", "YTM", "Δ 1M"]) {
      expect(described(name), name).not.toHaveAccessibleDescription(/RV book, read/);
    }
  });
});

describe("E-CV-11 every market and rating column is an RV-book column", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-04T15:00:00+00:00"));
  });
  // The chooser's own "market" group, read from the catalogue, plus the four ratings read from the book.
  const MARKET = COVERAGE_COLUMNS.filter((item) => item.group === "market");
  const RATINGS = [
    ["Composite rating", "rating"],
    ["Moody's", "agency:moodys"],
    ["S&P", "agency:sp"],
    ["Fitch", "agency:fitch"],
  ] as const;
  const CASES = [...MARKET.map((item) => [item.header, item.key] as const), ...RATINGS];

  it.each(CASES)("%s (%s) carries the note", async (header, key) => {
    draw(data(), OLDER, ["issuer", key]);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByRole("columnheader", { name: header })).toHaveAccessibleDescription(
      expect.stringContaining(NOTE),
    );
  });

  it("the classification columns carry none", async () => {
    draw(data(), OLDER, ["rv:bics", "rv:l3", "rv:sub-group"]);
    await act(async () => {
      await Promise.resolve();
    });
    for (const header of screen.getAllByRole("columnheader")) {
      expect(header).not.toHaveAccessibleDescription(/RV book, read/);
    }
  });
});
