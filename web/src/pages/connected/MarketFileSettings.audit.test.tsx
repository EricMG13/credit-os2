/** E-CV-10: the Market file section shows at most one result message at a time. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";
import { KESTREL, status, stubFetch } from "./MarketFileSettings.support";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const messages = () =>
  screen
    .getAllByRole("status")
    .map((node) => node.textContent)
    .filter((text) => text.trim() !== "");

describe("one result message at a time", () => {
  it("removes the previous sub-form's message when another save starts", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const current = status({ bindings: [KESTREL], aliases: [] });
    stubFetch(() => ({ body: current }));
    render(<MarketFileSettings />);
    fireEvent.click(await screen.findByRole("button", { name: "Save settings" }));
    await screen.findByText("Market file settings saved.");
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    await screen.findByText("Binding cleared.");
    await waitFor(() => {
      expect(messages()).toEqual(["Binding cleared."]);
    });
  });
});
