import { cleanup, render, screen, within } from "@testing-library/react";
import { PATHWAYS } from "../../connected/api";
import { PATHWAY_QUESTIONS } from "../../connected/start/pathways";
import { PurposeCards } from "./Purpose";

afterEach(() => {
  cleanup();
});

const cards = (time: (id: string) => string | undefined) =>
  Object.entries(PATHWAYS).map(([id, p]) => {
    const duration = time(id);
    return {
      id,
      title: p.label,
      description: PATHWAY_QUESTIONS[id] ?? "",
      modules: id === "custom" ? "Your own modules" : "3 base modules",
      ...(duration ? { time: duration } : {}),
    };
  });

function draw(items: Parameters<typeof PurposeCards>[0]["purposes"], value: string | null = null) {
  render(
    <PurposeCards label="Pathway" value={value} onChange={() => undefined} purposes={items} />,
  );
}

describe("pathway cards", () => {
  it("asks the pathway's question on every card, in the PATHWAYS order", () => {
    draw(cards(() => "~25 min"));
    const radios = within(screen.getByRole("radiogroup", { name: "Pathway" })).getAllByRole(
      "radio",
    );
    expect(radios.map((r) => r.getAttribute("value"))).toEqual(Object.keys(PATHWAYS));
    expect(Object.keys(PATHWAY_QUESTIONS)).toEqual(Object.keys(PATHWAYS));
    for (const [id, p] of Object.entries(PATHWAYS)) {
      const radio = screen.getByRole("radio", { name: p.label });
      expect(radio.closest("label")).toHaveTextContent(PATHWAY_QUESTIONS[id] ?? "?");
    }
    expect(PATHWAY_QUESTIONS.lite_credit_assessment).toBe(
      "Is the credit sound, and how far is its first break?",
    );
    // Owner, 2026-11-25: earnings and peers are in every assessment, so Deep names what it adds.
    expect(PATHWAY_QUESTIONS.deep_credit_assessment).toBe(
      "Beyond the full assessment: how do rating triggers, market prices against fundamentals and recovery by class change the view?",
    );
    expect(Object.values(PATHWAY_QUESTIONS).join(" ")).not.toMatch(/CP-/);
  });

  it("shows the leading Clock icon, explicit duration, and plain labelled module count", () => {
    draw(
      cards((id) =>
        id === "credit_snapshot" ? "Not yet timed" : id === "custom" ? "Time varies" : "~25 min",
      ),
    );
    const full = screen.getByRole("radio", { name: "Full credit assessment" }).closest("label");
    const notTimed = within(full as HTMLElement).getByText("Not yet timed");
    expect(notTimed).toHaveClass("font-medium", "text-text-small-strong", "tabular-nums");
    expect(notTimed.querySelector("svg")).toHaveAttribute("aria-hidden", "true");

    const lite = screen.getByRole("radio", { name: "Lite credit assessment" }).closest("label");
    const modules = within(lite as HTMLElement).getByText("3 base modules");
    expect(modules).toBeVisible();
    expect(modules).toHaveClass("text-text-small-strong", "tabular-nums");
    expect(modules).not.toHaveClass("font-mono", "border");
    const timed = within(lite as HTMLElement).getByText("~25 min");
    expect(timed).toHaveClass("font-medium", "text-text-small-strong", "tabular-nums");
    expect(timed.querySelector("svg")).toHaveAttribute("aria-hidden", "true");

    const custom = screen.getByRole("radio", { name: "Custom selection" }).closest("label");
    expect(within(custom as HTMLElement).getByText("Time varies")).toBeVisible();
    expect(within(custom as HTMLElement).getByText("Your own modules")).toHaveClass(
      "text-text-small-strong",
      "tabular-nums",
    );
  });

  it("marks the selected card with the filled mark as well as colour", () => {
    draw(
      cards(() => "~25 min"),
      "relative_value",
    );
    const labelFor = (name: string) => screen.getByRole("radio", { name }).closest("label");
    const selected = screen.getByRole("radio", { name: PATHWAYS.relative_value?.label });
    const rvLabel = labelFor(PATHWAYS.relative_value?.label ?? "");
    const euLabel = labelFor(PATHWAYS.earnings_update?.label ?? "");
    expect(selected).toBeChecked();
    expect(rvLabel?.querySelectorAll('[data-part="selected-mark"]').length).toBe(1);
    expect(euLabel?.querySelectorAll('[data-part="selected-mark"]').length).toBe(0);
    expect(rvLabel?.querySelectorAll("svg").length).toBe(2);
    expect(euLabel?.querySelectorAll("svg").length).toBe(1);
    expect(selected.closest("label")).toHaveClass("border-action", "bg-surface-selected");
  });

  it("renders zero cap bars, cap legends, or depth dot bars", () => {
    draw(cards(() => "~25 min"));
    expect(
      document.querySelectorAll("[data-part=cap-track], [data-part=cap-fill], [data-part=depth]"),
    ).toHaveLength(0);
    expect(screen.queryByText(/the cap against the largest cap shown/)).toBeNull();
    expect(document.body.textContent).not.toMatch(/\bCap\b|USD|Depth \d of 5/);
  });
});
