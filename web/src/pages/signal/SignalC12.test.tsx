import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { format2With, serve, showLive } from "./live/test-helpers";
import { show } from "./test-helpers";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Signal UI hygiene fixes", () => {
  it("reveals unavailable time and market choices when Filters opens with no approved sources", () => {
    show("/signal/no-sources/feed/latest");

    expect(screen.getByText("No approved sources yet")).toBeVisible();
    expect(screen.queryByRole("combobox", { name: "Time window" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Market filter" })).toBeNull();
    expect(screen.queryByRole("button", { name: "CLOs" })).toBeNull();
    expect(screen.queryByRole("option", { name: "1Y" })).toBeNull();

    const toggle = screen.getByRole("button", { name: "Filters" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveClass("min-h-9", "border-border-control");

    fireEvent.click(toggle);

    expect(screen.getByRole("button", { name: "Filters", expanded: true })).toBe(toggle);
    const time = screen.getByRole("combobox", { name: "Time window" });
    expect(time).toBeVisible();
    expect(time).toBeDisabled();
    expect(within(time).getByRole("option", { name: "1Y" })).toBeInTheDocument();
    const markets = screen.getByRole("group", { name: "Market filter" });
    expect(within(markets).getByRole("button", { name: "CLOs" })).toBeDisabled();
  });

  it("removes the duplicate inner vertical Settings sidebar and unifies Admin role wording", async () => {
    serve(format2With());
    showLive("#/signal/main/settings/sources");

    const sectionsTabs = await screen.findByRole("tablist", { name: "Settings sections" });
    expect(sectionsTabs).not.toHaveAttribute("aria-orientation", "vertical");
    expect(sectionsTabs.closest("div")?.className).not.toContain(
      "xl:grid-cols-[200px_minmax(0,1fr)]",
    );

    fireEvent.click(screen.getByRole("button", { name: "Propose a source" }));
    expect(
      await screen.findByText("A proposed source brings no stories until an Admin approves it."),
    ).toBeVisible();
    expect(screen.queryByText(/until the owner approves it/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    fireEvent.click(within(sectionsTabs).getByRole("tab", { name: "Issuers" }));
    fireEvent.click(await screen.findByRole("button", { name: "New issuer" }));
    expect(
      await screen.findByText(
        "10 digits. With one, the issuer's SEC filings are proposed as a source for an Admin to approve.",
      ),
    ).toBeVisible();
  });
});
