// Trend card drawing (A4.1, A4.2). Expected values are hand-written from the batch rulings.
import { cleanup, render, screen, within } from "@testing-library/react";
import { Coverage } from "../Coverage";
import type { Coverage as Data } from "../coverageData";
import { build, fact, NET } from "./replyFixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

function serve(body: Data) {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) =>
      Promise.resolve(
        address.includes("/connected/screens")
          ? new Response("{}", { status: 404 })
          : new Response(JSON.stringify(body), { status: 200 }),
      ),
    ),
  );
}

const series = (a: string, b: string, c: string) =>
  build(
    ["a"],
    [
      fact("a", NET, a, "x", "FY2022", null),
      fact("a", NET, b, "x", "FY2023", null),
      fact("a", NET, c, "x", "FY2024"),
    ],
  );

const trendRegion = () => screen.findByRole("region", { name: "Trend" });

async function chart() {
  render(<Coverage />);
  // G-24: no view buttons; the Trend card is on the page and its link is asked of that card (the grid holds one too).
  const card = within(await trendRegion())
    .getByRole("link", { name: "Issuer A" })
    .closest("li") as HTMLElement;
  return card.querySelector("svg") as SVGSVGElement;
}

const num = (node: Element | null, name: string) => Number(node?.getAttribute(name));

describe("A4.1: the end label sits on the side away from its line", () => {
  it("rising from the first dot: the label is below it", async () => {
    serve(series("1.00", "2.00", "3.00"));
    const svg = await chart();
    const label = svg.querySelector("text") as SVGTextElement;
    expect(label.textContent).toBe("1.00x");
    expect(num(label, "y")).toBeGreaterThan(num(svg.querySelector("circle"), "cy"));
  });

  it("falling from the first dot: the label is above it", async () => {
    serve(series("3.00", "2.00", "1.00"));
    const svg = await chart();
    const label = svg.querySelector("text") as SVGTextElement;
    expect(label.textContent).toBe("3.00x");
    expect(num(label, "y")).toBeLessThan(num(svg.querySelector("circle"), "cy"));
  });

  it("L2: the end label carries the halo class", async () => {
    serve(series("1.00", "2.00", "3.00"));
    const svg = await chart();
    const label = svg.querySelector("text") as SVGTextElement;
    expect(label.getAttribute("class")).toContain("cs-cov-tick-end");
  });

  it("a label below the dot stays above the period labels", async () => {
    serve(series("1.00", "2.00", "3.00"));
    const svg = await chart();
    const texts = [...svg.querySelectorAll("text")];
    const period = texts.find((node) => node.textContent === "FY22") as SVGTextElement;
    expect(num(texts[0] ?? null, "y")).toBeLessThan(num(period, "y") - 8);
  });
});

describe("A4.2: a long card title is one line with the full name on hover", () => {
  it("clamps the title link and keeps the full name in title", async () => {
    serve(series("1.00", "2.00", "3.00"));
    await chart();
    // G-24: asked of the Trend card.
    const link = within(screen.getByRole("region", { name: "Trend" })).getByRole("link", {
      name: "Issuer A",
    });
    expect(link.className).not.toContain("truncate");
    const clamp = link.querySelector(".truncate") as HTMLElement;
    expect(clamp.tagName).toBe("SPAN");
    expect(clamp.textContent).toBe("Issuer A");
    expect(clamp.className).not.toMatch(/\b(inline-)?flex\b/u);
    expect(link.getAttribute("title")).toBe("Issuer A");
  });
});
