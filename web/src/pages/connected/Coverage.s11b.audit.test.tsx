import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Coverage } from "./Coverage";
import { build } from "./coverage/replyFixture";

function serve(screens: () => Response) {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) =>
      Promise.resolve(
        address.includes("/connected/screens")
          ? screens()
          : new Response(JSON.stringify(build(["a", "b"], [])), { status: 200 }),
      ),
    ),
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("S11.1 ride-along: the blocked-Save reason is visible text, read once, linked by aria-describedby", async () => {
  serve(() => new Response("{}", { status: 500 }));
  render(<Coverage />);
  const save = await screen.findByRole<HTMLButtonElement>(
    "button",
    { name: "Save screen" },
    { timeout: 5000 },
  );
  const reason = await screen.findByText("Saved screens must load before a screen can be saved.");
  expect(save.hasAttribute("title")).toBe(false);
  expect(reason.className).not.toContain("sr-only");
  expect(save.getAttribute("aria-describedby")).toBe(reason.id);
  expect(reason.id).not.toBe("");
});

/** Lay the Quartiles card's heading 1300px down a 900px viewport; everything else is on screen. */
function cardBelowTheFold() {
  vi.spyOn(window, "innerHeight", "get").mockReturnValue(900);
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const below = this.tagName === "H2" && this.textContent === "Quartiles and peers";
    const top = below ? 1300 : 100;
    return { top, bottom: top + 30, left: 0, right: 0, width: 0, height: 30 } as DOMRect;
  });
  return scroll;
}

it("E-CV-13: opening a panel brings the Quartiles and peers heading into view and focuses the panel heading", async () => {
  serve(() => new Response('{"screens":[]}', { status: 200 }));
  render(<Coverage />);
  const open = await screen.findByRole("button", { name: "Open Issuer A panel" });
  const scroll = cardBelowTheFold();
  fireEvent.click(open);
  const heading = await screen.findByRole("heading", { level: 2, name: "Quartiles and peers" });
  await waitFor(() => {
    expect(scroll.mock.contexts).toContain(heading);
  });
  expect(document.activeElement).toBe(screen.getByRole("heading", { level: 3, name: "Issuer A" }));
});

it("E-CV-13: a panel already on screen does not move the page", async () => {
  serve(() => new Response('{"screens":[]}', { status: 200 }));
  render(<Coverage />);
  const open = await screen.findByRole("button", { name: "Open Issuer A panel" });
  const scroll = cardBelowTheFold();
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    top: 100,
    bottom: 130,
  } as DOMRect);
  fireEvent.click(open);
  await screen.findByRole("heading", { level: 2, name: "Quartiles and peers" });
  expect(scroll).not.toHaveBeenCalled();
});

it("E-CV-15: the Issuers card spans its own rows; the side stack's extra rows are an empty spacer", async () => {
  serve(() => new Response('{"screens":[]}', { status: 200 }));
  // Content 100px in the Issuers card, 400px in each side card (and 400px of card around it).
  const real = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "offsetHeight");
  Object.defineProperty(HTMLElement.prototype, "offsetHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return this.closest("section[aria-label='Issuers']") ? 100 : 400;
    },
  });
  try {
    render(<Coverage />);
    const card = (await screen.findByRole("region", { name: "Issuers" })).closest("section");
    await waitFor(() => {
      expect(card?.style.gridRow).toBe("span 3"); // 100px needs three 32px rows with their gaps
    });
    const spacer = document.querySelector<HTMLElement>("[aria-hidden='true'].col-span-8");
    expect(Number(spacer?.style.gridRow.replace("span ", ""))).toBeGreaterThan(3);
  } finally {
    if (real) Object.defineProperty(HTMLElement.prototype, "offsetHeight", real);
  }
});

it("E-CV-15: the Issuers card is drawn at its natural height inside its row span (self-start)", async () => {
  serve(() => new Response('{"screens":[]}', { status: 200 }));
  render(<Coverage />);
  const card = (await screen.findByRole("region", { name: "Issuers" })).closest("section");
  const rule = "[&>section>section[aria-label='Issuers']]:self-start";
  expect(card?.parentElement?.parentElement?.className).toContain(rule);
  expect(card?.parentElement?.getAttribute("aria-label")).toBe("Coverage");
});
