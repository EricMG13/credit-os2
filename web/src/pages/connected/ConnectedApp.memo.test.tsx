import { cleanup, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type * as CleanShellModule from "../../clean-sheet/CleanShell";
import { ConnectedApp } from "./ConnectedApp";

type CleanShellProps = ComponentProps<typeof CleanShellModule.CleanShell>;

const { seenSections, seenQuickItems, seenPaletteHandlers, recordShellProps } = vi.hoisted(() => {
  const sections: CleanShellProps["sections"][] = [];
  const quickItems: CleanShellProps["quickItems"][] = [];
  const handlers: CleanShellProps["onPaletteOpenChange"][] = [];
  return {
    seenSections: sections,
    seenQuickItems: quickItems,
    seenPaletteHandlers: handlers,
    recordShellProps: (
      props: Pick<CleanShellProps, "sections" | "quickItems" | "onPaletteOpenChange">,
    ) => {
      sections.push(props.sections);
      quickItems.push(props.quickItems);
      handlers.push(props.onPaletteOpenChange);
    },
  };
});

vi.mock("../../clean-sheet/CleanShell", async (importOriginal) => {
  const actual = await importOriginal<typeof CleanShellModule>();
  return {
    ...actual,
    CleanShell: ({ sections, quickItems, onPaletteOpenChange, children }: CleanShellProps) => {
      recordShellProps({ sections, quickItems, onPaletteOpenChange });
      return <>{children}</>;
    },
  };
});

afterEach(() => {
  cleanup();
  seenSections.length = 0;
  seenQuickItems.length = 0;
  seenPaletteHandlers.length = 0;
  vi.unstubAllGlobals();
});

describe("ConnectedApp memoization", () => {
  it("keeps sections and quickItems referentially stable across route re-renders", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<ConnectedApp path="/missing-a" search="" mode="synthetic" />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(seenSections.length).toBeGreaterThanOrEqual(1);
    expect(seenQuickItems.length).toBeGreaterThanOrEqual(1);

    rerender(<ConnectedApp path="/missing-b" search="" mode="synthetic" />);
    expect(seenSections.length).toBeGreaterThanOrEqual(2);
    expect(seenQuickItems.length).toBeGreaterThanOrEqual(2);
    const [initialSections] = seenSections;
    const [initialQuickItems] = seenQuickItems;
    expect(initialSections).toBeDefined();
    expect(initialQuickItems).toBeDefined();
    expect(seenSections[1]).toBe(initialSections);
    expect(seenQuickItems[1]).toBe(initialQuickItems);
    expect(seenPaletteHandlers[0]).toBeTypeOf("function");
    for (const sections of seenSections) {
      expect(sections).toBe(initialSections);
    }
    for (const quickItems of seenQuickItems) {
      expect(quickItems).toBe(initialQuickItems);
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
