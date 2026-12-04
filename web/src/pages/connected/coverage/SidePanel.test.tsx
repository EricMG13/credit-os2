import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { Coverage } from "../coverageData";
import { SidePanel } from "./SidePanel";
import { groupOf, rowsOf, type Reply } from "./model";
import { build, fact, instrument, NET, type Options, type Rating } from "./replyFixture";

afterEach(cleanup);

function panel(data: Reply, depth: "compact" | "detailed", key = "a", onClose = vi.fn()) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  const rows = rowsOf(data, group);
  const row = rows.find((item) => item.issuer.key === key);
  if (!row) throw new Error("no row");
  return render(
    <SidePanel data={data} group={group} rows={rows} row={row} onClose={onClose} depth={depth} />,
  );
}

const news: NonNullable<Coverage["news"]> = {
  a: {
    count7d: 1,
    flag: null,
    latest: { headline: "A story", date: "2026-11-30" },
    stories: [{ headline: "A story", date: "2026-11-30", kind: "news", id: 1 }],
    channel: "/issuer/a",
  },
};

describe("SidePanel", () => {
  it("draws quartile marks for an issuer in a cohort of three", () => {
    const data = build(
      ["a", "b", "c"],
      [fact("a", NET, "2.00", "x"), fact("b", NET, "3.00", "x"), fact("c", NET, "4.00", "x")],
    );
    const { container } = panel(data, "compact");
    expect(container.querySelector(".cs-cov-quartile")).not.toBeNull();
    expect(screen.getByText(/3 issuers, computed/)).toBeTruthy();
  });

  it("the Signal link and the news-error words are in Detailed only (S6-Q15, R16 findings 2 and 4)", () => {
    const withNews = { ...build(["a"], []), news };
    panel(withNews, "compact");
    expect(screen.queryByRole("link", { name: "Open the Signal channel" })).toBeNull();
    cleanup();
    panel(withNews, "detailed");
    expect(screen.getByRole("link", { name: "Open the Signal channel" })).toHaveAttribute(
      "href",
      "/signal/issuer/a",
    );
    expect(screen.getByText("A story", { exact: false })).toBeTruthy();
    cleanup();
    panel({ ...build(["a"], []), newsError: "news unavailable" }, "detailed");
    expect(
      within(screen.getByRole("region", { name: "Latest stories" })).getByText("news unavailable"),
    ).toBeTruthy();
  });

  it("Detailed Ratings say there is no agency rating where none is written", () => {
    panel(build(["a"], []), "detailed");
    expect(
      within(screen.getByRole("region", { name: "Ratings" })).getByText(/No agency rating/),
    ).toBeTruthy();
  });

  it("Detailed Ratings draw a written composite", () => {
    const rating: Rating = {
      composite: "B+",
      bucket: "B",
      source: null,
      instrument: null,
      agencies: [],
      unmapped: [],
    };
    panel(build(["a"], [], { ratings: { a: rating } }), "detailed");
    expect(within(screen.getByRole("region", { name: "Ratings" })).getByText("B+")).toBeTruthy();
  });

  it("an issuer with no run draws its name as text, with no report link", () => {
    const data = build(["a"], []);
    const bare: Reply = { ...data, issuers: data.issuers.map((item) => ({ ...item, runs: [] })) };
    const group = groupOf(bare.periodGroups, null);
    if (!group) throw new Error("no group");
    const rows = rowsOf(bare, group);
    const row = rows[0];
    if (!row) throw new Error("no row");
    render(<SidePanel data={bare} group={group} rows={rows} row={row} onClose={vi.fn()} />);
    expect(
      screen.getByRole("heading", { level: 3, name: "Issuer A" }).querySelector("a"),
    ).toBeNull();
    expect(screen.queryByRole("link", { name: "Open report" })).toBeNull();
  });

  it("Close panel calls onClose once", () => {
    const onClose = vi.fn();
    panel(build(["a"], []), "compact", "a", onClose);
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("draws a negative 3Y DM in the inline form, not in brackets (S6-Q28)", () => {
    const data = build(["a"], [], {
      instruments: [instrument("a", 1, { dm: { text: "-25", unit: "bps" } })],
    });
    panel(data, "compact");
    const text = within(
      screen.getByRole("region", { name: "Figures against the group" }),
    ).getByText(/3Y DM/).parentElement?.textContent;
    expect(text).toContain("–25bps");
    expect(text).not.toContain("(25bps)");
  });

  it("the panel is not a nested complementary landmark", () => {
    panel(build(["a"], []), "compact");
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("Compact draws no news-error text", () => {
    panel({ ...build(["a"], []), newsError: "news unavailable" }, "compact");
    expect(screen.queryByText("news unavailable")).toBeNull();
  });

  describe("the stale mark (C3-Q6): one per card", () => {
    const MARK = '[title="Last good read of the RV book"]';
    const withDm = (rv: Options) =>
      build(["a"], [], {
        ...rv,
        instruments: [instrument("a", 1, { dm: { text: "400", unit: "bps" } })],
      });

    it("none when the file is fresh", () => {
      const { container } = panel(withDm({}), "compact");
      expect(container.querySelectorAll(MARK)).toHaveLength(0);
    });

    const keptTab = (): Options => ({
      rv: {
        tabs: [
          {
            tab: "book",
            readAt: "2026-11-30T09:00:00Z",
            stale: true,
            headers: {},
            sector: { l1: "Communications", l2: "Telecommunications" },
          },
        ],
      },
    });
    const valueMarks = (container: HTMLElement) =>
      Array.from(container.querySelectorAll("span.tabular-nums")).filter((el) =>
        el.querySelector(MARK),
      );

    it("one at card level, in no value element, when the file is stale", () => {
      const { container } = panel(withDm({ rv: { stale: true } }), "compact");
      expect(container.querySelectorAll(MARK)).toHaveLength(1);
      expect(valueMarks(container)).toHaveLength(0);
      expect(
        within(screen.getByRole("region", { name: "Figures against the group" })).queryByTitle(
          "Last good read of the RV book",
        ),
      ).toBeNull();
    });

    it("one at card level, in no value element, when only the issuer's tab is kept", () => {
      const { container } = panel(withDm(keptTab()), "compact");
      expect(container.querySelectorAll(MARK)).toHaveLength(1);
      expect(valueMarks(container)).toHaveLength(0);
    });

    it("one, on the sector line, when the issuer holds no 3Y DM and its sector is a stale read", () => {
      const data = build(["a"], [], { rv: { stale: true } });
      const { container } = panel(data, "compact");
      expect(container.querySelectorAll(MARK)).toHaveLength(1);
      expect(container.querySelector("header")?.querySelector(MARK)).not.toBeNull();
    });

    it("none when the sector is not known: nothing is read to be stale", () => {
      const data = build(["a"], [], { rv: { stale: true, sectors: {} } });
      const { container } = panel(data, "compact");
      expect(container.querySelectorAll(MARK)).toHaveLength(0);
    });
  });
});
