import { fireEvent, render, screen } from "@testing-library/react";
import { NavigationRail, railLinks } from "./NavigationRail";

// L-S1f answer key (controller-owned): a hover-expanded rail overlays the page; only the pinned
// state pushes it. The DOM contract is data-pinned (the pinned prop) beside data-expanded.
function renderRail(pinned: boolean) {
  render(
    <NavigationRail
      links={railLinks()}
      current="library"
      pinned={pinned}
      togglePinned={() => undefined}
      compact={false}
      toggleDensity={() => undefined}
      theme="system"
      setTheme={() => undefined}
      account={null}
      symbol="symbol.svg"
    />,
  );
  return screen.getByRole("navigation", { name: "Areas" });
}

// RTL's pointerEnter/pointerLeave also fire pointerOver/pointerOut, which React listens to. jsdom
// may drop pointerType from the init, so a capture listener on the nav's parent sets it on the
// event before React's root listener reads it.
function pointer(type: "pointerEnter" | "pointerLeave", nav: HTMLElement) {
  const force = (event: Event) => {
    if ((event as Event & { pointerType?: string }).pointerType !== "mouse") {
      Object.defineProperty(event, "pointerType", { value: "mouse" });
    }
  };
  document.addEventListener("pointerover", force, true);
  document.addEventListener("pointerout", force, true);
  try {
    fireEvent[type](nav, { pointerType: "mouse" });
  } finally {
    document.removeEventListener("pointerover", force, true);
    document.removeEventListener("pointerout", force, true);
  }
}

describe("NavigationRail overlay contract", () => {
  it("a. unpinned and untouched: collapsed, not pinned", () => {
    const nav = renderRail(false);
    expect(nav).toHaveAttribute("data-expanded", "false");
    expect(nav).toHaveAttribute("data-pinned", "false");
  });

  it("b. unpinned mouse hover expands without pinning; leaving collapses", () => {
    const nav = renderRail(false);
    pointer("pointerEnter", nav);
    expect(nav).toHaveAttribute("data-expanded", "true");
    expect(nav).toHaveAttribute("data-pinned", "false");
    pointer("pointerLeave", nav);
    expect(nav).toHaveAttribute("data-expanded", "false");
    expect(nav).toHaveAttribute("data-pinned", "false");
  });

  it("c. pinned prop: pinned and expanded", () => {
    const nav = renderRail(true);
    expect(nav).toHaveAttribute("data-pinned", "true");
    expect(nav).toHaveAttribute("data-expanded", "true");
  });
});
