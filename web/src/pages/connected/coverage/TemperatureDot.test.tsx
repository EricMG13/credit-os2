import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TemperatureDot } from "./TemperatureDot";

describe("TemperatureDot", () => {
  it("names the band, draws no text, and colours warm amber and hot red", () => {
    const { container, rerender } = render(
      <TemperatureDot mark={{ level: "warm", band: "5.5x–7.0x warm band" }} />,
    );
    const dot = screen.getByRole("button");
    expect(dot).toHaveAttribute("data-temperature", "warm");
    expect(dot).toHaveAttribute("data-band", "5.5x–7.0x warm band");
    expect(dot).toHaveAttribute("aria-label", "warm: 5.5x to 7.0x band");
    expect(dot.textContent).toBe("");
    expect(container.querySelector(".bg-pastel-amber-ink")).not.toBeNull();
    rerender(<TemperatureDot mark={{ level: "hot", band: "7.0x and above: hot band" }} />);
    expect(screen.getByRole("button")).toHaveAttribute(
      "aria-label",
      "hot: 7.0x and above: hot band",
    );
    expect(container.querySelector(".bg-pastel-red-ink")).not.toBeNull();
  });

  it("has a trigger of 24 px (size-6), inside a 32 px row (L3)", () => {
    render(<TemperatureDot mark={{ level: "hot", band: "below 2.0x: hot band" }} />);
    expect(screen.getByRole("button").className).toContain("size-6");
  });

  it("draws the band as a tooltip on keyboard focus", async () => {
    render(<TemperatureDot mark={{ level: "warm", band: "2.0x–2.5x warm band" }} />);
    fireEvent.keyDown(document.body, { key: "Tab" });
    act(() => {
      screen.getByRole("button").focus();
    });
    expect(await screen.findByRole("tooltip")).toHaveTextContent("2.0x–2.5x warm band");
  });
});
