import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GroupHeader, RunsPart } from "./parts";

function twoRuns(idA: string, idB: string) {
  return [
    { id: idA, label: "Run A", changesHref: "/ca", deliverablesHref: "/da" },
    { id: idB, label: "Run B", changesHref: "/cb", deliverablesHref: "/db" },
  ];
}

function expectLinksDescribedByRunLabels() {
  const changes = screen.getAllByRole("link", { name: "Changes" });
  const deliverables = screen.getAllByRole("link", { name: "Deliverables" });
  expect(changes[0]).toHaveAccessibleDescription("Run A");
  expect(changes[1]).toHaveAccessibleDescription("Run B");
  expect(deliverables[0]).toHaveAccessibleDescription("Run A");
  expect(deliverables[1]).toHaveAccessibleDescription("Run B");
}

describe("parts", () => {
  it("GroupHeader expanded state and toggle", () => {
    const onToggle = vi.fn();
    render(<GroupHeader l1="Health Care" count={3} collapsed={false} onToggle={onToggle} />);
    const button = screen.getByRole("button");
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(button).toHaveClass("sticky", "left-0");
    expect(button.textContent).toBe("Health Care (3)");
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("RunsPart lists every run with its own links", () => {
    render(<RunsPart runs={twoRuns("a", "b")} />);
    expect(screen.getByText("Run A")).toBeInTheDocument();
    expect(screen.getByText("Run B")).toBeInTheDocument();
    const hrefs = screen.getAllByRole("link").map((l) => l.getAttribute("href"));
    expect(hrefs).toEqual(["/ca", "/da", "/cb", "/db"]);
    const changes = screen.getAllByRole("link", { name: "Changes" });
    expect(changes.map((l) => l.getAttribute("href"))).toEqual(["/ca", "/cb"]);
    expect(changes).toHaveLength(2);
    expectLinksDescribedByRunLabels();
  });

  it("RunsPart lists Coverage link alongside run links when coverageHref is set", () => {
    render(<RunsPart runs={twoRuns("a", "b")} coverageHref="/coverage?issuer=alpha" />);
    expect(screen.getByRole("link", { name: "View in Coverage" })).toHaveAttribute(
      "href",
      "/coverage?issuer=alpha",
    );
  });

  it("RunsPart keeps each label id a single token when run ids contain whitespace", () => {
    render(<RunsPart runs={twoRuns("run a", "run b")} />);
    expectLinksDescribedByRunLabels();
    for (const name of ["Run A", "Run B"]) {
      expect(screen.getByText(name).id).toMatch(/^\S+$/);
    }
  });
});
