import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AgencyMark, dateText } from "./AgencyMark";

afterEach(cleanup);

describe("dateText", () => {
  it("formats ISO dates as day month year and keeps non-ISO or invalid dates trimmed as written", () => {
    expect(dateText("2024-09-30")).toBe("30 Sep 2024");
    expect(dateText(" 2024-01-05 ")).toBe("5 Jan 2024");
    expect(dateText("entered at run start")).toBe("entered at run start");
    expect(dateText("2024-13-01")).toBe("2024-13-01");
    expect(dateText("2024-00-10")).toBe("2024-00-10");
    expect(dateText("2024-02-32")).toBe("2024-02-32");
  });
});

describe("AgencyMark", () => {
  it("renders symbol, watch mark, and formatted date", () => {
    render(
      <AgencyMark item={{ agency: "Moody's", symbol: "Ba2", watch: "Neg", date: "2024-09-30" }} />,
    );
    expect(screen.getByText("Ba2")).toBeInTheDocument();
    expect(screen.getByText("on watch")).toHaveClass("sr-only");
    expect(screen.getByTitle("on watch Neg")).toHaveTextContent("on watch Neg");
    expect(screen.getByText("30 Sep 2024")).toBeInTheDocument();
  });

  it("announces unstated dates via title and sr-only text, and supports stacked layout", () => {
    const { container } = render(
      <AgencyMark item={{ agency: "S&P", symbol: "BB", watch: null, date: null }} stacked />,
    );
    const root = container.firstElementChild;
    expect(root).toHaveAttribute("title", "date not stated");
    expect(root).toHaveClass("flex-col", "leading-tight");
    expect(screen.getByText(", date not stated")).toHaveClass("sr-only");
  });
});
