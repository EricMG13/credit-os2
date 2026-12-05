import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Coverage } from "./Coverage";
import { build } from "./coverage/replyFixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ql F-WCV-004", () => {
  it("No save is offered where no screen service exists", async () => {
    // A service that hosts no saved screens answers 404 (react_frontend/screens.py).
    vi.stubGlobal(
      "fetch",
      vi.fn((address: string) =>
        Promise.resolve(
          address.includes("/connected/screens")
            ? new Response("{}", { status: 404 })
            : new Response(JSON.stringify(build(["a"], [])), { status: 200 }),
        ),
      ),
    );
    render(<Coverage />);
    await screen.findByRole("region", { name: "Coverage grid" });
    // Lets the screen list's reply settle.
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(screen.queryByText("No saved screens")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save screen" })).toBeNull();
  });
});
