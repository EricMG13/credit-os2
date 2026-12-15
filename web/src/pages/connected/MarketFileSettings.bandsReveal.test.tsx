// Save with an invalid band in the closed panel reveals it (MarketFileSettings TemperatureBands onInvalidCapture).
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";
import { status } from "./MarketFileSettings.support";

it("Save with an invalid band in the closed panel opens it and posts nothing", async () => {
  const initial = status();
  const fetch = vi.fn<typeof globalThis.fetch>(() => Promise.resolve(Response.json(initial)));
  vi.stubGlobal("fetch", fetch);
  render(<MarketFileSettings />);
  const trigger = await screen.findByRole("button", { name: "Credit temperature bands" });
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error("no panel");
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  const [first] = Array.from(panel.querySelectorAll<HTMLInputElement>('input[type="number"]'));
  if (!first) throw new Error("no band input");
  fireEvent.change(first, { target: { value: "" } });
  expect(first.validity.valid).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("hidden");
  expect(fetch.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  vi.unstubAllGlobals();
});
