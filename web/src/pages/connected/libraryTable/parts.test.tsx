import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GroupHeader, RunsPart } from "./parts";

describe("parts", () => {
  it("GroupHeader expanded state and toggle", () => {
    const onToggle = vi.fn();
    render(<GroupHeader l1="Health Care" count={3} collapsed={false} onToggle={onToggle} />);
    const button = screen.getByRole("button");
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(button.textContent).toBe("Health Care (3)");
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("RunsPart lists every run with its own links", () => {
    render(
      <RunsPart
        runs={[
          { id: "a", label: "Run A", changesHref: "/ca", deliverablesHref: "/da" },
          { id: "b", label: "Run B", changesHref: "/cb", deliverablesHref: "/db" },
        ]}
      />,
    );
    expect(screen.getByText("Run A")).toBeInTheDocument();
    expect(screen.getByText("Run B")).toBeInTheDocument();
    const hrefs = screen.getAllByRole("link").map((l) => l.getAttribute("href"));
    expect(hrefs).toEqual(["/ca", "/da", "/cb", "/db"]);
  });
});
