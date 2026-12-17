/**
 * Independent answer key for AK-DG11 (docs/superpowers/specs/2026-12-16-design-grill-fixes.md):
 * Start run › Purpose cards render Clock + explicit duration + plain labelled module count with
 * zero cap bars, zero depth dot meters, and zero USD figures across roles, levels, and modes.
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Purpose, PurposeCards } from "../../run/start/Purpose";
import { PurposeFields } from "./PurposeStep";
import type { IntakeView } from "./intake";

afterEach(cleanup);

const CAPS: Record<string, string> = {
  lite_credit_assessment: "20",
  credit_snapshot: "30",
  deep_credit_assessment: "50",
  earnings_update: "20",
  relative_value: "20",
  covenant_refinancing: "20",
  distressed_restructuring: "20",
  portfolio_decision: "20",
  credit_screening: "10",
  custom: "50",
};

const POPULATED_PROFILES = {
  lite_credit_assessment: { typical_minutes: 25, depth: 2 },
  credit_snapshot: { typical_minutes: 85, depth: 4 },
  deep_credit_assessment: { typical_minutes: null, depth: 5 },
};

function makeView(over: Partial<IntakeView> = {}): IntakeView {
  return {
    caps: CAPS,
    modules: ["CP-0", "CP-1"],
    run: {
      as_of: "2026-06-30",
      pathway: "credit_snapshot",
      run_type: "research",
      case_kind: "public",
    },
    synthetic: false,
    earnings: false,
    level: "basic",
    busy: undefined,
    changePathway: () => undefined,
    changePurpose: () => undefined,
    changeRun: () => undefined,
    changeLevel: () => undefined,
    ...over,
  } as unknown as IntakeView;
}

function cardLabel(title: string) {
  return screen.getByRole("radio", { name: title }).closest("label") as HTMLElement;
}

describe("AK-DG11: Purpose cards duration, module count, and zero-price UI", () => {
  it.each([
    { level: "basic", synthetic: false, expectedCount: 9 },
    { level: "basic", synthetic: true, expectedCount: 9 },
    { level: "advanced", synthetic: false, expectedCount: 10 },
    { level: "advanced", synthetic: true, expectedCount: 10 },
  ])(
    "omits cap bars, depth bars, and USD strings ($level, synthetic=$synthetic)",
    ({ level, synthetic, expectedCount }) => {
      render(
        <PurposeFields
          view={makeView({
            level,
            synthetic,
            profiles: POPULATED_PROFILES,
            run: {
              as_of: "2026-06-30",
              pathway: level === "advanced" ? "custom" : "credit_snapshot",
              run_type: "research",
              case_kind: synthetic ? "synthetic" : "public",
            },
          })}
        />,
      );
      const group = screen.getByRole("radiogroup", { name: "Pathway" });
      expect(within(group).getAllByRole("radio")).toHaveLength(expectedCount);
      expect(
        document.querySelectorAll("[data-part=cap-track], [data-part=cap-fill], [data-part=depth]"),
      ).toHaveLength(0);
      expect(document.body.textContent).not.toMatch(/USD|\bCap\b|Spending cap|Bar length/i);
      if (level === "basic") {
        expect(screen.queryByRole("radio", { name: "Custom selection" })).toBeNull();
      } else {
        expect(screen.getByRole("radio", { name: "Custom selection" })).toBeInTheDocument();
      }
    },
  );

  it("renders Clock + explicit duration and plain module count on preset cards", () => {
    render(<PurposeFields view={makeView({ level: "advanced", profiles: POPULATED_PROFILES })} />);

    const cases: [string, string, string][] = [
      ["Lite credit assessment", "~25 min", "10 base modules"],
      ["Full credit assessment", "~1 h 25 min", "18 base modules"],
      ["Deep credit assessment", "Not yet timed", "21 base modules"],
      ["Credit screening", "Not yet timed", "5 base modules"],
    ];

    for (const [title, expectedTime, expectedModules] of cases) {
      const card = cardLabel(title);
      const timeEl = within(card).getByText(expectedTime);
      expect(timeEl).toHaveClass("font-medium", "text-text-small-strong", "tabular-nums");
      expect(timeEl).not.toHaveClass("text-text-secondary", "text-text-tertiary");
      const clockIcon = timeEl.querySelector("svg");
      expect(clockIcon).not.toBeNull();
      expect(clockIcon).toHaveAttribute("aria-hidden", "true");

      const modulesEl = within(card).getByText(expectedModules);
      expect(modulesEl).toHaveClass("text-text-small-strong", "tabular-nums");
      expect(modulesEl).not.toHaveClass("font-mono", "border", "text-text-secondary");
    }

    const custom = cardLabel("Custom selection");
    const customTime = within(custom).getByText("Time varies");
    expect(customTime).toHaveClass("text-text-small-strong", "tabular-nums");
    expect(customTime.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(within(custom).getByText("Your own modules")).toHaveClass(
      "text-text-small-strong",
      "tabular-nums",
    );
  });

  it("falls back to Not yet timed across presets when pathway profiles are missing", () => {
    render(<PurposeFields view={makeView({ level: "basic" })} />);
    const radios = within(screen.getByRole("radiogroup", { name: "Pathway" })).getAllByRole(
      "radio",
    );
    expect(radios).toHaveLength(9);
    for (const radio of radios) {
      const card = radio.closest("label") as HTMLElement;
      const fallback = within(card).getByText("Not yet timed");
      expect(fallback.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    }
  });

  it("omits USD 0.00 from synthetic walkthrough labels and hides them in live mode", () => {
    const { rerender } = render(
      <PurposeFields view={makeView({ level: "advanced", synthetic: true })} />,
    );
    const full = cardLabel("Full credit assessment");
    expect(full).toHaveTextContent("Full walkthrough");
    expect(full).not.toHaveTextContent("USD");

    const custom = cardLabel("Custom selection");
    expect(custom).toHaveTextContent("Four documented walkthroughs");
    expect(custom).not.toHaveTextContent("USD");

    const lite = cardLabel("Lite credit assessment");
    expect(lite).toHaveTextContent("Explore only · Review available");

    rerender(<PurposeFields view={makeView({ level: "advanced", synthetic: false })} />);
    expect(screen.queryByText("Full walkthrough")).toBeNull();
    expect(screen.queryByText("Four documented walkthroughs")).toBeNull();
    expect(screen.queryByText("Explore only · Review available")).toBeNull();
  });

  it("updates Purpose intro copy without cap wording", () => {
    render(
      <Purpose
        chosen="a"
        purposes={[
          { id: "a", title: "Alpha", description: "First", modules: "4 modules" },
          { id: "b", title: "Beta", description: "Second", modules: "5 modules" },
        ]}
      />,
    );
    expect(screen.getByText("The purpose decides which modules run.")).toBeVisible();
    expect(screen.queryByText(/how much of the cap/i)).toBeNull();
    expect(cardLabel("Alpha").querySelectorAll('[data-part="selected-mark"]')).toHaveLength(1);
    expect(cardLabel("Beta").querySelectorAll('[data-part="selected-mark"]')).toHaveLength(0);
  });

  it("distinguishes selected-mark SVG from Clock SVG when duration is shown", () => {
    render(
      <PurposeCards
        label="Pathway"
        value="a"
        onChange={() => undefined}
        purposes={[
          { id: "a", title: "Alpha", description: "First", modules: "4 modules", time: "~25 min" },
          {
            id: "b",
            title: "Beta",
            description: "Second",
            modules: "5 modules",
            time: "Not yet timed",
          },
        ]}
      />,
    );
    expect(cardLabel("Alpha").querySelectorAll('[data-part="selected-mark"]')).toHaveLength(1);
    expect(cardLabel("Alpha").querySelectorAll("svg")).toHaveLength(2);
    expect(cardLabel("Beta").querySelectorAll('[data-part="selected-mark"]')).toHaveLength(0);
    expect(cardLabel("Beta").querySelectorAll("svg")).toHaveLength(1);
  });
});
