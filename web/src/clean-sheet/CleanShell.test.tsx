import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../pages/connected/LibraryIndex";
import { CleanShell, useRegisterQuickItems } from "./CleanShell";
import { CommandPalette, safeHref, type PaletteDestination } from "./CommandPalette";

afterEach(() => {
  cleanup();
  window.localStorage.removeItem("credit-os:density");
  window.localStorage.removeItem("credit-os:navigation-pinned");
  window.localStorage.removeItem("credit-os:theme");
  delete document.documentElement.dataset.theme;
  vi.unstubAllGlobals();
});
const SECTIONS = [
  { area: "library", href: "/" },
  { area: "coverage", href: "/coverage" },
  { area: "run", href: "/runs" },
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
    // G-18: the logo moved from the top bar to the top of the rail, as the home link (Q3)
    expect(banner.querySelector("img")).toBeNull();
    expect(within(banner).queryByText("Credit OS")).toBeNull();
    const logo = screen.getByRole("link", { name: "Credit OS home" });
    expect(logo).toHaveAttribute("href", "/coverage");
    expect(logo.querySelector("img")?.getAttribute("src")).toBe("./symbol.svg");
    const railFirst = rendered.container.querySelector(".cs-rail-content")?.firstElementChild;
    expect(railFirst).toBe(logo);
    expect(railFirst?.querySelector("img")?.getAttribute("src")).toBe("./symbol.svg");
    expect(screen.getByText("Credit OS").classList.contains("cs-rail-label")).toBe(true);
    expect(within(banner).queryByRole("navigation")).toBeNull();
    expect(within(banner).queryByRole("button", { name: "Compact" })).toBeNull();
    const nav = screen.getByRole("navigation", { name: "Areas" });
    const navLinks = within(nav).getAllByRole("link");
    expect(navLinks.map((el) => [el.textContent, el.getAttribute("href")])).toEqual([
      ["Credit OS", "/coverage"],
      ["Coverage", "/coverage"],
      ["Library", "/"],
      ["Signal", "/signal"],
      ["Runs", "/runs"],
    ]);
    expect(navLinks[2]).toHaveAttribute("aria-current", "page");
    expect(navLinks[1]).not.toHaveAttribute("aria-current");
    expect(nav).not.toContainElement(within(banner).getByRole("link", { name: "Start run" }));
    const main = screen.getByRole("main");
    expect(main).toHaveClass("cs-main");
    expect(main.className).not.toMatch(/\bp-\d|\bsm:p-\d/);
    fireEvent.click(screen.getByRole("link", { name: "Skip to content" }));
    expect(main).toHaveFocus();
    expect(rendered.container.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("announces automatic expansion, keeps the rail open inside it, and remembers the pin", () => {
    const view = () => (
      <CleanShell current="coverage" sections={SECTIONS}>
        <p>Page</p>
      </CleanShell>
    );
    const first = render(view());
    const rail = screen.getByRole("navigation", { name: "Areas" });
    const pin = within(rail).getByRole("button", { name: "Pin navigation" });
    const coverage = within(rail).getByRole("link", { name: "Coverage" });
    const library = within(rail).getByRole("link", { name: "Library" });
    // jsdom does not calculate the focus-visible pseudo-class. Chromium exercises real Tab.
    const focusTests = [coverage, library].map((link) =>
      vi.spyOn(link, "matches").mockImplementation((selector) => selector === ":focus-visible"),
    );
    expect(pin).toHaveAttribute("aria-expanded", "false");
    expect(within(rail).getByRole("status")).toHaveTextContent("Navigation collapsed");
    act(() => {
      coverage.focus();
    });
    expect(pin).toHaveAttribute("aria-expanded", "true");
    act(() => {
      library.focus();
    });
    expect(within(rail).getByRole("status")).toHaveTextContent("Navigation expanded");
    act(() => {
      screen.getByRole("main").focus();
    });
    expect(pin).toHaveAttribute("aria-expanded", "false");
    focusTests.forEach((mock) => {
      mock.mockRestore();
    });
    fireEvent.pointerEnter(rail, { pointerType: "mouse" });
    expect(pin).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(pin);
    fireEvent.pointerLeave(rail);
    expect(pin).toHaveAttribute("aria-expanded", "true");
    first.unmount();

    render(view());
    const restored = screen.getByRole("button", { name: "Pin navigation" });
    expect(restored).toHaveAttribute("aria-pressed", "true");
    expect(restored).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(restored);
    expect(restored).toHaveAttribute("aria-pressed", "false");
    expect(restored).toHaveAttribute("aria-expanded", "false");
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
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const densityButton = screen.getByRole("button", { name: "Compact" });
    expect(densityButton).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(densityButton);
    expect(root).toHaveAttribute("data-density", "compact");
    expect(densityButton).toHaveAccessibleName("Compact");
    expect(densityButton).toHaveAttribute("aria-pressed", "true");
    expect(addSpy.mock.calls.length).toBe(initialCalls);
    fireEvent.click(densityButton);
    expect(root).toHaveAttribute("data-density", "comfortable");
    expect(densityButton).toHaveAttribute("aria-pressed", "false");
    expect(densityButton).toHaveAccessibleName("Compact");
    addSpy.mockRestore();
  });

  it("persists compact density across remounts in localStorage", () => {
    const first = render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <p>Page</p>
      </CleanShell>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    fireEvent.click(screen.getByRole("button", { name: "Compact" }));
    first.unmount();
    const second = render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <p>Page</p>
      </CleanShell>,
    );
    expect(second.container.querySelector(".cs-root")).toHaveAttribute("data-density", "compact");
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    expect(screen.getByRole("button", { name: "Compact" })).toHaveAttribute("aria-pressed", "true");
  });

  it("offers a Theme radiogroup in the Account menu that applies and stores the choice", () => {
    render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <p>Page</p>
      </CleanShell>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const group = screen.getByRole("radiogroup", { name: "Theme" });
    const radios = within(group).getAllByRole("radio");
    expect(
      radios.map(
        (radio) =>
          radio.getAttribute("aria-label") ?? radio.closest("label")?.getAttribute("aria-label"),
      ),
    ).toEqual(["System", "Light", "Dark", "Dim"]);
    expect(within(group).getByRole("radio", { name: "Light" })).toBeChecked();
    // Review fix: the native radio takes the action accent and draws no outline of its own.
    const option = within(group).getByRole("radio", { name: "Dim" }).closest("label");
    expect(option).toHaveClass("accent-[var(--color-action)]", "[&_input]:outline-none");
    fireEvent.click(within(group).getByRole("radio", { name: "Dim" }));
    expect(document.documentElement.dataset.theme).toBe("dim");
    expect(window.localStorage.getItem("credit-os:theme")).toBe("dim");
    expect(within(group).getByRole("radio", { name: "Dim" })).toBeChecked();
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
    const searchButton = screen.getByRole("button", {
      name: "Search, open command palette",
    });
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

  it("cycles Tab between search and Close while results remain clickable", () => {
    const onSelect = vi.fn();
    render(<CommandPalette open items={PALETTE_ITEMS} onClose={vi.fn()} onSelect={onSelect} />);
    const input = screen.getByRole("combobox");
    const close = screen.getByRole("button", { name: "Close command palette" });
    const options = screen.getAllByRole("option");
    expect(input).toHaveFocus();
    expect(fireEvent.keyDown(input, { key: "Tab", ctrlKey: true })).toBe(true);
    expect(input).toHaveFocus();
    for (const shiftKey of [false, true]) {
      fireEvent.keyDown(input, { key: "Tab", shiftKey });
      expect.soft(close).toHaveFocus();
      fireEvent.keyDown(close, { key: "Tab", shiftKey });
      expect.soft(input).toHaveFocus();
    }
    for (const option of options) expect.soft(option.tabIndex).toBe(-1);
    const library = screen.getByRole("option", { name: /Library/ });
    expect.soft(fireEvent.mouseDown(library, { ctrlKey: true })).toBe(false);
    expect(input).toHaveFocus();
    fireEvent.click(library);
    expect(onSelect).toHaveBeenCalledWith(PALETTE_ITEMS[0]);
  });

  it("fades the list's bottom edge so a clipped row does not end mid-text (T0.5 L4)", () => {
    render(<CommandPalette open items={PALETTE_ITEMS} onClose={vi.fn()} />);
    expect(screen.getByRole("listbox", { name: "Destinations" }).className).toContain("mask-image");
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

  it("wires live issuers from ReportLibrary into CommandPalette and updates placeholder dynamically", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json({
            catalogue: {
              real: [
                {
                  id: "atlas-deep-2025",
                  name: "Atlas Components",
                  issuer: "Atlas Components",
                  ticker: "ATLC",
                  title: "Deep credit assessment",
                  date: "2025-12-31",
                  sector: "Consumer Discretionary & Retail",
                  period: "FY2025",
                  metrics: {},
                },
                {
                  id: "atlas-lite-2026",
                  name: "Atlas Components",
                  issuer: "Atlas Components",
                  ticker: "ATLC",
                  title: "Lite credit assessment",
                  date: "2026-03-31",
                  sector: "Consumer Discretionary & Retail",
                  period: "LTM Mar-26",
                  metrics: {},
                },
              ],
            },
            workspace: {
              runs: {
                deep: {
                  folder: "atlas-deep-2025",
                  issuerKey: "atlas",
                  pathway: "deep_credit_assessment",
                  publicationVerified: true,
                  assessmentScope: "standard",
                  lead: {
                    module: "CP-2",
                    output: "atlas-deep-2025/CP-2.md",
                    sha256: "e".repeat(64),
                    line: 12,
                    text: "Stable.",
                  },
                },
                lite: {
                  folder: "atlas-lite-2026",
                  issuerKey: "atlas",
                  pathway: "lite_credit_assessment",
                  publicationVerified: true,
                  assessmentScope: "standard",
                },
              },
            },
          }),
        ),
      ),
    );
    render(
      <CleanShell current="library" sections={[SECTIONS[0], SECTIONS[1]]}>
        <ReportLibrary />
      </CleanShell>,
    );
    await screen.findByRole("rowheader", { name: /Atlas Components/ }); // G-19: a table row
    fireEvent.click(
      screen.getByRole("button", {
        name: "Search, open command palette",
      }),
    );
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    const combobox = within(dialog).getByRole("combobox");
    expect(combobox).toHaveAttribute("placeholder", "Search destinations and issuers");
    expect(combobox).toHaveAccessibleName("Search destinations and issuers");
    fireEvent.change(combobox, { target: { value: "Atlas" } });
    const atlasOptions = within(dialog).getAllByRole("option", { name: /Atlas Components/ });
    expect(atlasOptions).toHaveLength(2);
    expect(atlasOptions[0]).toHaveAttribute("href", "/report/atlas-deep-2025");
    expect(atlasOptions[0]).toHaveAccessibleName(/Atlas Components.*Issuers/);
    expect(atlasOptions[1]).toHaveAttribute("href", "/report/atlas-lite-2026");

    // Exact date query matches only the newer related Lite run, not the December Deep primary item.
    fireEvent.change(combobox, { target: { value: "31 March 2026" } });
    const marchOptions = within(dialog).getAllByRole("option");
    expect(marchOptions).toHaveLength(1);
    expect(marchOptions[0]).toHaveAttribute("href", "/report/atlas-lite-2026");
  });

  it("disambiguates same-day related runs with UTC times in CommandPalette", async () => {
    const lite = (id: string, publishedAt: string) => ({
      cat: {
        id,
        name: "Atlas Components",
        issuer: "Atlas Components",
        ticker: "ATLC",
        title: "Lite credit assessment",
        date: "2026-03-31",
        sector: "Industrials",
        period: "LTM Mar-26",
        metrics: {},
      },
      run: {
        folder: id,
        issuerKey: "atlas",
        pathway: "lite_credit_assessment",
        publicationVerified: true,
        assessmentScope: "standard",
        publishedAt,
      },
    });
    const pm = lite("atlas-lite-pm", "2026-03-31T16:45:00Z");
    const am = lite("atlas-lite-am", "2026-03-31T09:15:00Z");
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json({
            catalogue: {
              real: [
                {
                  ...pm.cat,
                  id: "atlas-deep-2025",
                  title: "Deep credit assessment",
                  date: "2025-12-31",
                  period: "FY2025",
                },
                pm.cat,
                am.cat,
              ],
            },
            workspace: {
              runs: {
                deep: {
                  ...pm.run,
                  folder: "atlas-deep-2025",
                  pathway: "deep_credit_assessment",
                  publishedAt: "2025-12-31T12:00:00Z",
                  lead: {
                    module: "CP-2",
                    output: "atlas-deep-2025/CP-2.md",
                    sha256: "e".repeat(64),
                    line: 12,
                    text: "Stable.",
                  },
                },
                pm: pm.run,
                am: am.run,
              },
            },
          }),
        ),
      ),
    );
    render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <ReportLibrary />
      </CleanShell>,
    );
    await screen.findByRole("rowheader", { name: /Atlas Components/ }); // G-19: a table row
    fireEvent.click(
      screen.getByRole("button", {
        name: "Search, open command palette",
      }),
    );
    fireEvent.change(within(screen.getByRole("dialog")).getByRole("combobox"), {
      target: { value: "31 March 2026" },
    });
    expect(screen.getByText("Newer · 31 March 2026 (16:45 UTC)")).toBeVisible();
    expect(screen.getByText("Newer · 31 March 2026 (09:15 UTC)")).toBeVisible();
  });

  it("syncs aria-selected and .is-active when Tab moves focus onto a palette option", () => {
    render(<CommandPalette open items={PALETTE_ITEMS} onClose={vi.fn()} />);
    const options = screen.getAllByRole("option");
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.focus(options[1] as HTMLElement);
    expect(options[1]).toHaveAttribute("aria-selected", "true");
    expect(options[1]).toHaveClass("is-active");
    expect(options[0]).toHaveAttribute("aria-selected", "false");
  });

  it("names destination search when there are no issuer results", () => {
    render(<CommandPalette open items={PALETTE_ITEMS} onClose={vi.fn()} />);
    const input = screen.getByRole("combobox", { name: "Search destinations" });
    expect(input).toHaveAttribute("placeholder", "Search destinations");
  });

  it("registers and cleans up child quickItems via useRegisterQuickItems", () => {
    const childItems = [dest("cov-rv", "RV Book"), dest("cov-pf", "Portfolio")];
    function Child({ active }: { active: boolean }) {
      useRegisterQuickItems(active ? childItems : []);
      return <span>Child</span>;
    }
    const { rerender } = render(
      <CleanShell current="coverage" sections={SECTIONS}>
        <Child active />
      </CleanShell>,
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: "Search, open command palette",
      }),
    );
    expect(screen.getByRole("option", { name: /RV Book/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Portfolio/ })).toBeInTheDocument();
    rerender(
      <CleanShell current="coverage" sections={SECTIONS}>
        <Child active={false} />
      </CleanShell>,
    );
    expect(screen.queryByRole("option", { name: /RV Book/ })).toBeNull();
  });

  it("sanitizes hrefs in safeHref, CleanShell links, and CommandPalette options", () => {
    expect(safeHref("/")).toBe("/");
    expect(safeHref("/coverage?tab=1")).toBe("/coverage?tab=1");
    expect(safeHref("?q=atlas")).toBe("?q=atlas");
    expect(safeHref("#main")).toBe("#main");
    for (const bad of [
      "",
      "javascript:alert(1)",
      "data:text/html,<script>",
      "//evil.example/path",
      "/\\evil.example/path",
      "https://evil.example/",
      "\n/coverage",
      "\u0000/coverage",
      "\u007f/coverage",
    ]) {
      expect(safeHref(bad), bad).toBe("#");
    }

    render(
      <CleanShell
        current="library"
        sections={[{ area: "library", href: "javascript:alert(1)" }]}
        action={{ href: "//evil.example", label: "Start run" }}
        quickItems={[
          {
            id: "bad-item",
            label: "Bad link",
            href: "javascript:void(0)",
            group: "Issuers",
          },
        ]}
      >
        <p>Body</p>
      </CleanShell>,
    );
    expect(screen.getByRole("link", { name: "Library" })).toHaveAttribute("href", "#");
    expect(screen.getByRole("link", { name: "Start run" })).toHaveAttribute("href", "#");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Search, open command palette",
      }),
    );
    expect(screen.getByRole("option", { name: /Bad link/ })).toHaveAttribute("href", "#");
  });

  it("mounts zero listbox or empty-status DOM nodes when CommandPalette is closed and gates ARIA", () => {
    const { container, rerender } = render(
      <CommandPalette open={false} items={PALETTE_ITEMS} onClose={vi.fn()} />,
    );
    expect(container.querySelector("ul[role='listbox']")).toBeNull();
    expect(container.querySelector("[role='option']")).toBeNull();
    expect(container.querySelector("[role='status']")).toBeNull();
    const input = container.querySelector("input[role='combobox']");
    expect(input).toHaveAttribute("aria-expanded", "false");
    expect(input).not.toHaveAttribute("aria-controls");
    expect(input).not.toHaveAttribute("aria-activedescendant");

    rerender(<CommandPalette open={false} items={[]} onClose={vi.fn()} />);
    expect(container.querySelector("[role='status']")).toBeNull();
  });

  it("groups options under headings and runs item-level onSelect on click or Enter without reload", () => {
    const onClose = vi.fn();
    const itemSelect = vi.fn();
    const grouped: PaletteDestination[] = [
      dest("lib", "Library"),
      { id: "act", label: "Start run", href: "/start", group: "Actions" },
      {
        id: "iss-1",
        label: "Draft Issuer",
        href: "/?q=Draft",
        group: "Issuers",
        onSelect: itemSelect,
      },
    ];
    const { rerender } = render(<CommandPalette open items={grouped} onClose={onClose} />);
    const listbox = screen.getByRole("listbox");
    expect(within(listbox).getAllByText("Destinations")).toHaveLength(1);
    expect(within(listbox).getAllByText("Actions")).toHaveLength(1);
    expect(within(listbox).getAllByText("Issuers")).toHaveLength(1);

    const issuerOption = screen.getByRole("option", { name: /Draft Issuer/ });
    // Modifier click preserves native link behaviour and does not trigger item.onSelect.
    fireEvent.click(issuerOption, { metaKey: true });
    expect(itemSelect).not.toHaveBeenCalled();

    const normalClick = fireEvent.click(issuerOption);
    expect(normalClick).toBe(false);
    expect(itemSelect).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalled();

    // Reopen the controlled dialog before exercising the keyboard journey.
    rerender(<CommandPalette open={false} items={grouped} onClose={onClose} />);
    rerender(<CommandPalette open items={grouped} onClose={onClose} />);
    const combobox = screen.getByRole("combobox");
    fireEvent.keyDown(combobox, { key: "ArrowDown" });
    fireEvent.keyDown(combobox, { key: "ArrowDown" });
    fireEvent.keyDown(combobox, { key: "Enter" });
    expect(itemSelect).toHaveBeenCalledTimes(2);
  });

  it("shows platform key caps on the search button and a key-hint footer in the palette", () => {
    render(
      <CleanShell current="library" sections={[SECTIONS[0]]}>
        <p>Body</p>
      </CleanShell>,
    );
    const button = screen.getByRole("button", {
      name: "Search, open command palette",
    });
    expect(button).toHaveAttribute("aria-keyshortcuts", "Meta+K Control+K");
    const caps = Array.from(button.querySelectorAll("kbd")).map((node) => node.textContent);
    expect(caps).toEqual([expect.stringMatching(/^(⌘|Ctrl)$/), "K"]);
    fireEvent.click(button);
    const footer = document.querySelector(".cs-palette-footer");
    expect(Array.from(footer?.querySelectorAll("kbd") ?? []).map((n) => n.textContent)).toEqual([
      "↑",
      "↓",
      "↵",
      "Esc",
    ]);
  });
});
