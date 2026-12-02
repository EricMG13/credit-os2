// S6 Phase B, key K2 (B2a): `PanelCard`, the frame of every side card. Written by hand from
// phase-b-s2-plan.md section 3.4 and K2 items 1-6, with M9 (the harness draws the cards in
// `layoutOrder(state)` order). The implementer does not edit, rename, skip or weaken it.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useReducer } from "react";
import { BentoGrid } from "@/components/kit/Bento";
import {
  initialLayout,
  layoutOrder,
  layoutReducer,
  type PanelId,
} from "../coverageBento/layoutModel";
import { PanelCard } from "./PanelCard";

afterEach(cleanup);

// layoutModel.ts:6-10: the titles are the card titles.
const SCATTER = "Scatter against DM";
const TREND = "Trend";
const NEVER = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;

/** Two cards, "scatter" and "trend", each with a `<p>` child, in `layoutOrder(state)` order (M9). */
function Harness({ trendBody = <p>trend body</p> }: { trendBody?: React.ReactNode }) {
  const [layout, dispatch] = useReducer(layoutReducer, undefined, initialLayout);
  const bodies: Partial<Record<PanelId, React.ReactNode>> = {
    scatter: <p>scatter body</p>,
    trend: trendBody,
  };
  return (
    <BentoGrid density="terminal" label="Coverage">
      {layoutOrder(layout).flatMap((id) =>
        id === "scatter" || id === "trend"
          ? [
              <PanelCard key={id} panel={id} layout={layout} dispatch={dispatch}>
                {bodies[id]}
              </PanelCard>,
            ]
          : [],
      )}
    </BentoGrid>
  );
}

const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const collapseButtons = () => screen.queryAllByRole("button", { name: /^Collapse/ });
/** The aria-label of each card: the direct children of the grid's region, in DOM order. */
const cards = () =>
  [...screen.getByRole("region", { name: "Coverage" }).children].map((node) =>
    node.getAttribute("aria-label"),
  );

it("1. a card is a region with a level-2 heading, an Expand button and a Compact / Detailed group", () => {
  render(<Harness />);
  const region = screen.getByRole("region", { name: SCATTER });
  expect(region).toBeTruthy();
  const heading = screen.getByRole("heading", { level: 2, name: SCATTER });
  expect(region.contains(heading)).toBe(true);
  expect(heading.getAttribute("tabindex")).toBe("-1");
  const expand = screen.getByRole("button", { name: `Expand ${SCATTER}` });
  expect(expand).toHaveAttribute("aria-expanded", "false");
  const group = screen.getByRole("radiogroup", { name: `${SCATTER} depth` });
  expect(region.contains(group)).toBe(true);
  expect(screen.getAllByRole("radio", { name: "Compact" })[0]).toBeChecked();
  expect(screen.getAllByRole("radio", { name: "Detailed" })[0]).not.toBeChecked();
  expect(region.textContent).toContain("scatter body");
});

it("M9: with nothing expanded the cards are in layoutOrder order (scatter, then trend)", () => {
  render(<Harness />);
  expect(cards()).toEqual([SCATTER, TREND]);
});

it("2. pressing Expand reads Collapse, is expanded, and moves focus to the card's heading", () => {
  render(<Harness />);
  press(`Expand ${SCATTER}`);
  const collapse = screen.getByRole("button", { name: `Collapse ${SCATTER}` });
  expect(collapse).toHaveAttribute("aria-expanded", "true");
  expect(document.activeElement).toBe(screen.getByRole("heading", { level: 2, name: SCATTER }));
});

it("M9: an expanded card is drawn first (layoutModel.ts:65-69)", () => {
  render(<Harness />);
  press(`Expand ${TREND}`);
  expect(cards()).toEqual([TREND, SCATTER]);
});

it("3. expanding another card collapses the first, with one Collapse at a time, and focus goes to the new heading", () => {
  render(<Harness />);
  press(`Expand ${SCATTER}`);
  press(`Expand ${TREND}`);
  expect(screen.getByRole("button", { name: `Expand ${SCATTER}` })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(collapseButtons()).toHaveLength(1);
  expect(collapseButtons()[0]).toHaveAccessibleName(`Collapse ${TREND}`);
  expect(document.activeElement).toBe(screen.getByRole("heading", { level: 2, name: TREND }));
});

it("4. collapsing returns focus to the card's own button, now Expand", () => {
  render(<Harness />);
  press(`Expand ${TREND}`);
  press(`Collapse ${TREND}`);
  const button = screen.getByRole("button", { name: `Expand ${TREND}` });
  expect(document.activeElement).toBe(button);
  expect(cards()).toEqual([SCATTER, TREND]);
});

it("5. a depth chip changes that card only and expands nothing", () => {
  render(<Harness />);
  const scatter = screen.getByRole("radiogroup", { name: `${SCATTER} depth` });
  const detailed = [...scatter.querySelectorAll<HTMLElement>('[role="radio"]')].find(
    (node) => node.textContent === "Detailed",
  );
  if (!detailed) throw new Error("no Detailed chip");
  fireEvent.click(detailed);
  expect(detailed).toBeChecked();
  const trend = screen.getByRole("radiogroup", { name: `${TREND} depth` });
  const compact = [...trend.querySelectorAll<HTMLElement>('[role="radio"]')].find(
    (node) => node.textContent === "Compact",
  );
  expect(compact).toBeChecked();
  expect(collapseButtons()).toHaveLength(0);
  expect(cards()).toEqual([SCATTER, TREND]);
});

it("6. null children draw nothing of the card", () => {
  const { container } = render(<Harness trendBody={null} />);
  expect(screen.queryByRole("region", { name: TREND })).toBeNull();
  expect(screen.queryByRole("heading", { name: TREND })).toBeNull();
  expect(screen.queryByRole("button", { name: `Expand ${TREND}` })).toBeNull();
  expect(screen.queryByRole("radiogroup", { name: `${TREND} depth` })).toBeNull();
  expect(container.textContent).not.toContain("Trend");
  expect(cards()).toEqual([SCATTER]);
});

it("draws no never-drawn word and no frame of R16 (class cs-cov-card)", () => {
  const { container } = render(<Harness />);
  expect(container.textContent).not.toMatch(NEVER);
  expect(container.textContent).not.toMatch(/\b(warm|hot)\b/i);
  expect(container.querySelector(".cs-cov-card")).toBeNull();
});
