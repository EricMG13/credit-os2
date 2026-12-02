// S6-B4b fix round 1 (Q-M1): an expanded card that stops being drawn gives the layout back.
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data } from "./coverageData";
import { build, fact, instrument, NET } from "./coverage/replyFixture";

configure({ asyncUtilTimeout: 4000 });

const KEYS = ["p1", "p2", "p3"];

function reply(): Data {
  return build(
    KEYS,
    KEYS.map((key, at) => fact(key, NET, String(at + 1), "x")),
    {
      instruments: KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: String((at + 1) * 100), unit: "bps" } }),
      ),
    },
  );
}

async function page() {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) =>
      Promise.resolve(
        address.includes("/connected/screens")
          ? new Response("{}", { status: 404 })
          : new Response(JSON.stringify(reply()), { status: 200 }),
      ),
    ),
  );
  render(<Coverage />);
  await screen.findByRole("region", { name: "Coverage grid" });
}

const cards = () =>
  [...screen.getByRole("region", { name: "Coverage" }).children]
    .filter((node) => node.tagName === "SECTION")
    .map((node) => node.getAttribute("aria-label"));
const search = (value: string) => {
  fireEvent.change(screen.getByRole("searchbox", { name: "Search issuers" }), {
    target: { value },
  });
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

describe("a card that stops being drawn", () => {
  it("gives the layout back when it is expanded, and returns collapsed", async () => {
    await page();
    fireEvent.click(screen.getByRole("button", { name: "Expand Trend" }));
    expect(cards()[1]).toBe("Trend");
    search("zzz");
    expect(screen.queryByRole("button", { name: "Collapse Trend" })).toBeNull();
    search("");
    expect(screen.getByRole("button", { name: "Expand Trend" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Collapse Trend" })).toBeNull();
    expect(cards()).toEqual(["Screens and filters", "Issuers", "Scatter against DM", "Trend"]);
  });

  it("keeps the selected issuer's card when search filters the issuer out", async () => {
    await page();
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer P3 panel" }));
    search("zzz");
    const region = screen.getByRole("region", { name: "Quartiles and peers" });
    expect(within(region).getByRole("heading", { level: 3, name: "Issuer P3" })).toBeTruthy();
  });
});
