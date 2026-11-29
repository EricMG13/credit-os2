import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CleanShell } from "./CleanShell";
import { CommandPalette, type PaletteDestination } from "./CommandPalette";

afterEach(cleanup);
const SECTIONS = [
  { area: "library", href: "/" },
  { area: "coverage", href: "/coverage" },
  { area: "run", href: "/runs", label: "Run activity" },
  { area: "signal", href: "/signal" },
] as const;
const dest = (id: string, label: string): PaletteDestination => ({
  id,
  label,
  href: `#${id}`,
  group: "Destinations",
});
const PALETTE_ITEMS = [dest("lib", "Library"), dest("cov", "Coverage")];

describe("CleanShell", () => {
  it("renders ./symbol.svg, Areas nav, cs-main without utility padding, and zero inline styles", () => {
    const rendered = render(
      <CleanShell
        current="library"
        sections={SECTIONS}
        action={{ href: "/start", label: "Start run" }}
      >
        <p>Body</p>
      </CleanShell>,
    );
    const banner = screen.getByRole("banner");
    expect(banner.querySelector("img")?.getAttribute("src")).toBe("./symbol.svg");
    expect(within(banner).getByText("Credit OS")).toBeVisible();
    const nav = within(banner).getByRole("navigation", { name: "Areas" });
    const navLinks = within(nav).getAllByRole("link");
    expect(navLinks.map((el) => [el.textContent, el.getAttribute("href")])).toEqual([
      ["Library", "/"],
      ["Coverage", "/coverage"],
      ["Run activity", "/runs"],
      ["Signal", "/signal"],
    ]);
    expect(navLinks[0]).toHaveAttribute("aria-current", "page");
    expect(navLinks[1]).not.toHaveAttribute("aria-current");
    expect(nav).not.toContainElement(within(banner).getByRole("link", { name: "Start run" }));
    const main = screen.getByRole("main");
    expect(main).toHaveClass("cs-main");
    expect(main.className).not.toMatch(/\bp-\d|\bsm:p-\d/);
    fireEvent.click(screen.getByRole("link", { name: "Skip to content" }));
    expect(main).toHaveFocus();
    expect(rendered.container.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("hides Start run when omitted and toggles density without rebinding dialog listeners", () => {
    const addSpy = vi.spyOn(HTMLDialogElement.prototype, "addEventListener");
    const rendered = render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <p>Page</p>
      </CleanShell>,
    );
    const initialCalls = addSpy.mock.calls.length;
    const root = rendered.container.querySelector(".cs-root");
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
    expect(root).toHaveAttribute("data-density", "comfortable");
    const densityButton = screen.getByRole("button", { name: "Comfortable density" });
    fireEvent.click(densityButton);
    expect(root).toHaveAttribute("data-density", "compact");
    expect(densityButton).toHaveAccessibleName("Compact density");
    expect(densityButton).toHaveAttribute("aria-pressed", "true");
    expect(addSpy.mock.calls.length).toBe(initialCalls);
    fireEvent.click(densityButton);
    expect(densityButton).toHaveAccessibleName("Comfortable density");
    addSpy.mockRestore();
  });

  it("guards global Cmd+K / Ctrl+K shortcuts, toggles closed from palette, and restores focus", () => {
    render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <input aria-label="Filter" />
      </CleanShell>,
    );
    const filterInput = screen.getByRole("textbox", { name: "Filter" });
    filterInput.focus();
    fireEvent.keyDown(filterInput, { key: "k", ctrlKey: true });
    fireEvent.keyDown(filterInput, { key: "k", metaKey: true, shiftKey: true });
    fireEvent.keyDown(filterInput, { key: "k", metaKey: true, repeat: true });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.keyDown(filterInput, { key: "k", metaKey: true });
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    expect(dialog).toHaveAttribute("open");
    const combobox = within(dialog).getByRole("combobox");
    expect(combobox).toHaveFocus();
    fireEvent.keyDown(combobox, { key: "k", ctrlKey: true });
    expect(dialog).not.toHaveAttribute("open");
    expect(filterInput).toHaveFocus();
    const searchButton = screen.getByRole("button", { name: "Search, open command palette" });
    searchButton.focus();
    fireEvent.click(searchButton);
    expect(dialog).toHaveAttribute("open");
    const closeButton = within(dialog).getByRole("button", { name: "Close command palette" });
    closeButton.focus();
    fireEvent.keyDown(closeButton, { key: "Escape" });
    expect(dialog).not.toHaveAttribute("open");
    expect(searchButton).toHaveFocus();
  });

  it("supports combobox ARIA, scrollIntoView, Enter anchor click while open once, and reset", () => {
    const onClose = vi.fn();
    const scrollSpy = vi.fn();
    const scrollDesc = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
    Element.prototype.scrollIntoView = scrollSpy;
    let openOnClick = false;
    const captureClick = (event: MouseEvent) => {
      if (!(event.target as HTMLElement).closest("a")) return;
      event.preventDefault();
      openOnClick = Boolean(document.querySelector("dialog")?.hasAttribute("open"));
    };
    document.addEventListener("click", captureClick, true);
    try {
      const { rerender } = render(<CommandPalette open items={PALETTE_ITEMS} onClose={onClose} />);
      const combobox = screen.getByRole("combobox");
      expect(combobox).toHaveAttribute("type", "text");
      expect(combobox).toHaveAttribute("aria-expanded", "true");
      expect(combobox).toHaveAttribute("aria-controls");
      const options = screen.getAllByRole("option");
      expect(options[0]?.parentElement?.getAttribute("role")).toBe("presentation");
      expect(combobox).toHaveAttribute("aria-activedescendant", options[0]?.id ?? "");
      fireEvent.change(combobox, { target: { value: "zzzz-no-match" } });
      expect(combobox).toHaveAttribute("aria-expanded", "false");
      expect(combobox).not.toHaveAttribute("aria-controls");
      expect(screen.getByRole("status")).toHaveTextContent("No matching destinations.");
      fireEvent.change(combobox, { target: { value: "e" } });
      fireEvent.keyDown(combobox, { key: "ArrowDown" });
      expect(screen.getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
      expect(scrollSpy).toHaveBeenCalledWith({ block: "nearest" });
      fireEvent.keyDown(combobox, { key: "Enter" });
      expect(openOnClick).toBe(true);
      expect(onClose).toHaveBeenCalledTimes(1);
      rerender(<CommandPalette open={false} items={PALETTE_ITEMS} onClose={onClose} />);
      rerender(<CommandPalette open items={PALETTE_ITEMS} onClose={onClose} />);
      expect(screen.getByRole("combobox")).toHaveValue("");
      expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
    } finally {
      if (scrollDesc) Object.defineProperty(Element.prototype, "scrollIntoView", scrollDesc);
      else delete (Element.prototype as Partial<Element>).scrollIntoView;
      document.removeEventListener("click", captureClick, true);
    }
  });

  it("wraps ArrowDown and ArrowUp from clampedIndex when items shrink while open", () => {
    const four = [...PALETTE_ITEMS, dest("run", "Runs"), dest("sig", "Signal")];
    const { rerender } = render(<CommandPalette open items={four} onClose={vi.fn()} />);
    const combobox = screen.getByRole("combobox");
    for (let step = 0; step < 3; step += 1) fireEvent.keyDown(combobox, { key: "ArrowDown" });
    rerender(<CommandPalette open items={four.slice(0, 3)} onClose={vi.fn()} />);
    fireEvent.keyDown(combobox, { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(combobox, { key: "ArrowUp" });
    expect(screen.getAllByRole("option")[2]).toHaveAttribute("aria-selected", "true");
  });
});
