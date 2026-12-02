import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { LimitationsCount } from "@/components/gap/LimitationsCount";
import { TraceButton } from "./TraceControl";
import { TraceDrawer } from "./TraceDrawer";
import { localTrace, traceState, type SourcedTrace } from "./TraceParts";

const oneReference = {
  ...localTrace("Cash", {}),
  sourceLinks: [{ label: "Annual filing", href: "/files/annual.pdf" }],
};

// §1.3: the highest state wins, the shape is not replaced by colour, and only plural counts draw.
const cases: [SourcedTrace, string, number, string, string, string][] = [
  [
    localTrace("Cash", { gaps: ["Not supplied"], limitations: ["Facility scope differs"] }),
    "gap",
    1,
    "triangle",
    "text-pastel-red-ink", // G-8: glyph ink is the pastel ink
    "Sources · 1 gap",
  ],
  [
    localTrace("Cash", {
      limitations: ["Facility scope differs", "Not tested"],
      basis: ["Reported"],
    }),
    "limitation",
    2,
    "diamond",
    "text-pastel-amber-ink", // G-8
    "Sources · 2 limitations",
  ],
  [
    localTrace("Cash", { basis: ["Reported"] }),
    "note",
    1,
    "info",
    "text-pastel-blue-ink", // G-8
    "Sources · 1 note",
  ],
  [
    oneReference,
    "source",
    1,
    "file",
    "text-pastel-grey-ink", // G-8
    "Show sources for Cash",
  ],
];

it.each(cases)(
  "selects and draws the spec's state for %#",
  (trace, state, count, shape, color, label) => {
    const status = traceState(trace);
    expect(status).toEqual({ state, count });
    render(<TraceButton label="Show sources for Cash" status={status} open={vi.fn()} />);
    const button = screen.getByRole("button", { name: label });
    expect(button).toHaveAttribute("data-trace-state", state);
    expect(button.querySelector("svg")).toHaveAttribute("data-shape", shape);
    expect(button.querySelector("svg")).toHaveClass(color);
    expect(within(button).queryByText(String(count), { exact: true }) !== null).toBe(count > 1);
  },
);

it("puts the exact written figure first, then limitations, basis and sources once", () => {
  const trace = {
    ...localTrace("Leverage", {
      recorded: [
        { label: "Value", value: "4.880" },
        { label: "Period", value: "FY2024 / 2024-09-30" },
        { label: "Unit", value: "x" },
      ],
      limitations: ["Not the covenant ratio."],
      basis: ["Reported EBITDA."],
      references: ["Annual filing, p. 71."],
    }),
    statement: "Cash was earmarked for a dividend.",
  };
  render(<TraceDrawer trace={trace} isOpen onClose={vi.fn()} />);
  const pane = within(screen.getByRole("dialog"));
  const sections = pane.getAllByRole("region");
  expect(sections.map((section) => section.getAttribute("aria-label"))).toEqual([
    "Findings",
    "Limitations",
    "Basis",
    "Source references",
  ]);
  const [findings] = sections;
  expect(findings?.querySelector("dl")?.textContent).toBe(
    "Value4.880PeriodFY2024 / 2024-09-30Unitx",
  );
  expect(findings).toHaveTextContent("Cash was earmarked for a dividend.");
  expect(pane.getByRole("list", { name: "Source icon legend" })).toHaveTextContent(
    "GapLimitationNoteSource only",
  );
});

it("announces the state on a legacy subject-labelled control", () => {
  render(
    <TraceButton
      label="Show sources for Cash"
      labelWithState={false}
      status={{ state: "gap", count: 1 }}
      open={vi.fn()}
    />,
  );
  expect(screen.getByRole("button", { name: "Show sources for Cash" })).toHaveAccessibleDescription(
    "Sources · 1 gap",
  );
});

it.each(["Escape", "Close"])(
  "returns keyboard focus to the limitations count on %s",
  async (stop) => {
    render(
      <LimitationsCount
        subject="Financial foundation"
        limitations={[
          "The credit agreement was not supplied.",
          "Quarterly trends were not rebuilt.",
          "The issuer does not split capital expenditure.",
        ]}
      />,
    );
    const button = screen.getByRole("button", { name: "3 limitations" });
    act(() => {
      button.focus();
    });
    fireEvent.click(button);
    const pane = screen.getByRole("dialog", { name: "Sources for Financial foundation" });
    await waitFor(() => {
      expect(pane.contains(document.activeElement)).toBe(true);
    });
    expect(
      within(pane).getByRole("region", { name: "Limitations" }).querySelectorAll("li"),
    ).toHaveLength(3);
    if (stop === "Escape") fireEvent.keyDown(document.activeElement ?? pane, { key: "Escape" });
    else fireEvent.click(within(pane).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(pane).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(button).toHaveFocus();
    });
  },
);
