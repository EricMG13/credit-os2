// The front page's wrapper around the sign-in panel: it is inert once the page starts to leave.
import { act, fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./field/DotField", () => ({ DotField: () => null }));
vi.mock("./SignInPanel", () => ({
  SignInPanel: ({ onSignedIn }: { onSignedIn: () => void }) => (
    <button type="button" onClick={onSignedIn}>
      confirm
    </button>
  ),
}));

describe("the panel wrapper", () => {
  it("is inert from the confirmed sign-in, so its controls cannot be focused during the sweep", async () => {
    const root = document.createElement("div");
    root.id = "root";
    document.body.append(root);
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: true,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    await act(async () => {
      await import("./main");
    });
    const wrapper = root.querySelector(".panel");
    expect(wrapper).not.toBeNull();
    expect(wrapper?.hasAttribute("inert")).toBe(false);
    const banner = root.querySelector(".banner");
    expect(banner).not.toBeNull();
    expect(root.querySelector("#explainer")).not.toBeNull();
    expect(banner?.closest("[inert]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "confirm" }));
    // The explainer is gone and the banner cannot be reached while the page sweeps.
    expect(root.querySelector("#explainer")).toBeNull();
    expect(banner?.closest("[inert]")).toBeInstanceOf(HTMLElement);
    expect(root.querySelector(".panel")?.className).toBe("panel leaving");
    expect(root.querySelector(".panel")?.hasAttribute("inert")).toBe(true);
    vi.unstubAllGlobals();
  });
});
