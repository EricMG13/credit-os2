import { render, screen } from "@testing-library/react";
import { Summary } from "./Summary";

const run = {
  spend: { value: "USD 7.40", bar: { label: "USD 7.40 of USD 25.00", value: 7.4, max: 25 } },
  finished: { value: "5 of 13", bar: { label: "5 of 13 modules", value: 5, max: 13 } },
  elapsed: { value: "16 min 12 s", note: "Started today at 14:38" },
};

describe("the run activity summary", () => {
  it("keeps module progress while omitting legacy spend", () => {
    render(<Summary run={run} />);
    expect(screen.getByText("Modules finished")).toBeVisible();
    expect(screen.queryByText(/USD|Spend and cap/i)).toBeNull();
  });

  it("keeps the elapsed figure and note", () => {
    render(<Summary run={run} />);
    expect(screen.getByText("16 min 12 s")).toBeVisible();
    expect(screen.getByText("Started today at 14:38")).toBeVisible();
  });
});
