import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useReducer } from "react";
import { BentoGrid } from "@/components/kit/Bento";
import {
  initialLayout,
  layoutOrder,
  layoutReducer,
  type LayoutState,
} from "../coverageBento/layoutModel";
import { PanelCard } from "./PanelCard";

afterEach(cleanup);

function Harness({ start }: { start?: LayoutState }) {
  const [layout, dispatch] = useReducer(layoutReducer, start ?? initialLayout());
  return (
    <BentoGrid density="terminal" label="Coverage">
      {layoutOrder(layout).flatMap((id) =>
        id === "issuer" || id === "trend"
          ? [
              <PanelCard key={id} panel={id} layout={layout} dispatch={dispatch} rows={6}>
                <p>{id} body</p>
              </PanelCard>,
            ]
          : [],
      )}
    </BentoGrid>
  );
}

describe("PanelCard", () => {
  it("passes its row units to the card", () => {
    render(<Harness />);
    expect(screen.getByRole("region", { name: "Trend" })).toHaveStyle({ gridRow: "span 6" });
  });

  it("an expanded card spans the full row; a collapsed one four columns", () => {
    render(<Harness />);
    expect(screen.getByRole("region", { name: "Trend" }).className).toContain("col-span-4");
    fireEvent.click(screen.getByRole("button", { name: "Expand Trend" }));
    expect(screen.getByRole("region", { name: "Trend" }).className).toContain("col-span-12");
  });

  it("a card drawn already expanded does not take focus on mount", () => {
    render(<Harness start={{ ...initialLayout(), expanded: "trend" }} />);
    expect(document.activeElement).toBe(document.body);
  });

  it("a card collapsed because another expanded takes no focus, whichever order they sit in", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Expand Trend" }));
    fireEvent.click(screen.getByRole("button", { name: "Expand Quartiles and peers" }));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { level: 2, name: "Quartiles and peers" }),
    );
    expect(screen.getByRole("button", { name: "Expand Trend" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("an expanded card re-ordered by layoutOrder still hands focus back to its own button on Collapse", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Expand Trend" }));
    fireEvent.click(screen.getByRole("button", { name: "Collapse Trend" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Expand Trend" }));
    // Collapse is not repeated focus: expanding the other card afterwards moves focus to its heading.
    fireEvent.click(screen.getByRole("button", { name: "Expand Quartiles and peers" }));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { level: 2, name: "Quartiles and peers" }),
    );
  });

  it("the depth chips keep their own value per card", () => {
    render(<Harness />);
    fireEvent.click(screen.getAllByRole("radio", { name: "Detailed" })[1] as HTMLElement);
    expect(screen.getAllByRole("radio", { name: "Detailed" })[1]).toBeChecked();
    expect(screen.getAllByRole("radio", { name: "Detailed" })[0]).not.toBeChecked();
  });
});
