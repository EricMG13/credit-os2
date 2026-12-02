// Own tests: the trend body at both depths, its trace button, and where its lines break (C-O4r).
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TrendView } from "./TrendView";
import { groupOf, rowsOf, type Reply } from "./model";
import { build, fact, NET } from "./replyFixture";

afterEach(cleanup);

const rowsOfData = (data: Reply) => {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no period group");
  return rowsOf(data, group);
};
const point = (period: string, value: string) => fact("z", NET, value, "x", period, null);
const lineCount = (container: HTMLElement) => container.querySelectorAll("polyline").length;

describe("TrendView lines and kinds", () => {
  it("never joins a fiscal year to a last-twelve-months period", () => {
    const data = build(["z"], [point("FY2021", "6.0"), point("FY2022", "5.0"), point("LTM Mar-23", "4.5"), point("LTM Jun-23", "4.0")]);
    const { container } = render(<TrendView data={data} rows={rowsOfData(data)} />);
    expect(container.querySelectorAll("circle")).toHaveLength(4);
    expect(lineCount(container)).toBe(2);
  });

  it("draws no line over a run of one point", () => {
    const data = build(["z"], [point("FY2021", "6.0"), point("FY2022", "5.0"), point("LTM Mar-23", "4.5")]);
    const { container } = render(<TrendView data={data} rows={rowsOfData(data)} />);
    expect(lineCount(container)).toBe(1);
  });

  it("keeps one line over one kind", () => {
    const data = build(["z"], [point("FY2021", "6.0"), point("FY2022", "5.0"), point("FY2023", "4.0")]);
    const { container } = render(<TrendView data={data} rows={rowsOfData(data)} />);
    expect(lineCount(container)).toBe(1);
  });
});

describe("TrendView depth and trace", () => {
  const data = () => build(["z"], [point("FY2021", "6.0"), point("FY2022", "5.0"), point("FY2023", "4.0")]);

  it("compact folds the table; detailed holds it open", () => {
    const { unmount } = render(<TrendView data={data()} rows={rowsOfData(data())} depth="compact" />);
    expect(screen.getByRole("region", { name: "Trend table", hidden: true }).closest("details")).not.toBeNull();
    unmount();
    render(<TrendView data={data()} rows={rowsOfData(data())} depth="detailed" />);
    expect(screen.getByRole("region", { name: "Trend table" }).closest("details")).toBeNull();
  });

  it("its one trace button counts the plotted figures and opens the drawer", async () => {
    render(<TrendView data={data()} rows={rowsOfData(data())} />);
    const button = screen.getByRole("button", { name: "Sources · 3 references" });
    expect(button).toHaveAttribute("aria-description", "Trend");
    fireEvent.click(button);
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});
