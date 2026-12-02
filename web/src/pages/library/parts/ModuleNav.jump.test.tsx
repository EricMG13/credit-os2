import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ModuleNav, StageNav, type NavModule, type PageSection } from "./ModuleNav";

afterEach(cleanup);

const modules: NavModule[] = [
  { id: "CP-1", name: "Financial foundation", state: "Delivered" },
  { id: "CP-2", name: "Credit analysis", state: "Delivered" },
];
const sections: PageSection[] = [
  { id: "sec-a", label: "Bottom line" },
  { id: "sec-b", label: "Sources", indicator: "gap" },
  { id: "sec-c", label: "Records", indicator: "limitation" },
];

function renderJump() {
  return render(
    <>
      <StageNav
        modules={modules}
        current="CP-1"
        hrefFor={(id) => `#modules/${id}`}
        sections={sections}
      />
      {sections.map(({ id }) => (
        <div key={id} id={id} tabIndex={-1} />
      ))}
    </>,
  );
}

const jump = () => within(screen.getByRole("list", { name: "On this page" }));

it("G-31 marks the current section with aria-current and one visible mark, and no other", () => {
  Element.prototype.scrollIntoView = vi.fn();
  renderJump();
  fireEvent.click(jump().getByRole("button", { name: /^Sources/ }));
  const current = jump()
    .getAllByRole("button")
    .filter((b) => b.getAttribute("aria-current") === "location");
  expect(current.map((b) => b.querySelector("span")?.textContent)).toEqual(["Sources"]);
  expect(document.querySelectorAll("[data-jump-mark]")).toHaveLength(1);
  expect(current[0]?.parentElement?.querySelector("[data-jump-mark]")).not.toBeNull();
});

it("G-31 draws each section's fixed label in page order, with its state named", () => {
  renderJump();
  const buttons = jump().getAllByRole("button");
  expect(buttons.map((b) => b.querySelector("span")?.textContent)).toEqual([
    "Bottom line",
    "Sources",
    "Records",
  ]);
  expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual([
    null,
    "Sources · gap",
    "Records · limitation",
  ]);
});

it("G-31 keeps every entry keyboard reachable with a 32px target", () => {
  renderJump();
  for (const button of jump().getAllByRole("button")) {
    expect(button.tabIndex).not.toBe(-1);
    expect(button.className).toContain("min-h-8");
  }
});

it("G-31 draws the limitation glyph as the kit's outline diamond and the gap as a glyph", () => {
  renderJump();
  const limitation = jump().getByRole("button", { name: "Records · limitation" });
  const diamond = limitation.querySelector("svg");
  expect(diamond).toHaveAttribute("viewBox", "0 0 16 16"); // C-S3-4: the kit's DiamondGlyph
  expect(diamond).toHaveAttribute("fill", "none");
  expect(diamond).not.toHaveAttribute("data-shape");
  const gap = jump().getByRole("button", { name: "Sources · gap" });
  expect(gap.querySelector("svg")).not.toBeNull();
});

it("G-31 uses no saturated blue for the current label", () => {
  Element.prototype.scrollIntoView = vi.fn();
  renderJump();
  const button = jump().getByRole("button", { name: /^Bottom line/ });
  fireEvent.click(button);
  expect(button.className).not.toMatch(/text-link|blue-[0-9]|brand-[0-9]/);
  const mark = document.querySelector("[data-jump-mark]");
  expect(mark?.className).not.toMatch(/(^|\s)(bg|text)-action/); // O-25
  expect(mark?.className).toContain("bg-pastel-blue-ink"); // O-25
});

it("G-31 draws the gap and limitation glyphs at one size", () => {
  renderJump();
  const gap = jump().getByRole("button", { name: "Sources · gap" }).querySelector("svg");
  const limitation = jump()
    .getByRole("button", { name: "Records · limitation" })
    .querySelector("svg");
  expect(gap?.getAttribute("class")).toContain("size-4");
  expect(limitation?.getAttribute("class")).toContain("size-4");
});

it("O-25 draws no signature-blue class anywhere in either navigator", () => {
  Element.prototype.scrollIntoView = vi.fn();
  const { container } = render(
    <>
      <StageNav
        modules={modules}
        current="CP-1"
        hrefFor={(id) => `#modules/${id}`}
        sections={sections}
      />
      <ModuleNav
        issuer="issuer"
        run="run"
        sections={[{ key: "bottom-line", label: "Bottom line", icon: "bottom-line" }]}
        active="bottom-line"
        onSection={vi.fn()}
        modules={[{ id: "business", name: "Business profile", state: "Delivered" }]}
        current="business"
      />
      {sections.map(({ id }) => (
        <div key={id} id={id} tabIndex={-1} />
      ))}
    </>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Sources · gap" }));
  const tokens = [...container.querySelectorAll("*")].flatMap((node) =>
    (node.getAttribute("class") ?? "").split(/\s+/),
  );
  expect(tokens.filter((token) => /^(border|bg|text)-action$/.test(token))).toEqual([]);
  expect(tokens).toContain("border-pastel-blue-ink");
});

it("G-31 leaves the Module page's navigator as it was", () => {
  const onSection = vi.fn();
  render(
    <ModuleNav
      issuer="issuer"
      run="run"
      sections={[
        { key: "bottom-line", label: "Bottom line", icon: "bottom-line" },
        { key: "limitations", label: "Limitations", icon: "limitations" },
      ]}
      active="limitations"
      onSection={onSection}
      modules={[{ id: "business", name: "Business profile", state: "Delivered" }]}
      current="business"
    />,
  );
  expect(screen.getByText("On this page")).toBeVisible();
  const list = within(screen.getByRole("list", { name: "On this page" }));
  expect(list.getAllByRole("button").map((b) => b.textContent)).toEqual([
    "Bottom line",
    "Limitations",
  ]);
  expect(list.getByRole("button", { name: "Limitations" })).toHaveAttribute(
    "aria-current",
    "location",
  );
  expect(list.getByRole("button", { name: "Bottom line" })).not.toHaveAttribute("aria-current");
  fireEvent.click(list.getByRole("button", { name: "Bottom line" }));
  expect(onSection).toHaveBeenCalledWith("bottom-line");
  expect(screen.getByRole("link", { name: "Business profile, Delivered" })).toHaveAttribute(
    "aria-current",
    "page",
  );
});
