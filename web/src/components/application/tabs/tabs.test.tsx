import { act, fireEvent, render, screen } from "@testing-library/react";
import { Tab, TabList, TabPanel, Tabs } from "./tabs";

function renderTabs(orientation: "horizontal" | "vertical" = "horizontal") {
  return render(
    <Tabs defaultSelectedKey="overview" orientation={orientation}>
      <TabList
        aria-label="Sections"
        orientation={orientation}
        type={orientation === "horizontal" ? "underline" : "line"}
      >
        <Tab id="overview">Overview</Tab>
        <Tab id="changes">Changes</Tab>
      </TabList>
      <TabPanel id="overview">First</TabPanel>
      <TabPanel id="changes">Second</TabPanel>
    </Tabs>,
  );
}

const hover = (tab: HTMLElement) => {
  fireEvent.pointerEnter(tab, { pointerType: "mouse" });
};

function expectSelectedUnderline(tab: HTMLElement) {
  expect(tab).toHaveClass("border-b-2", "text-brand-secondary");
  expect(tab).not.toHaveClass("border-fg-brand-primary_alt");
  const markers = tab.querySelectorAll("[data-motion]");
  expect(markers).toHaveLength(1);
  expect(markers.item(0)).toHaveAttribute("aria-hidden", "true");
}

describe.each(["horizontal", "vertical"] as const)("Tabs, %s", (orientation) => {
  it("draws the selected tab in the action colour with its line", () => {
    renderTabs(orientation);
    const selected = screen.getByRole("tab", { name: "Overview" });
    if (orientation === "horizontal") {
      expectSelectedUnderline(selected);
    } else {
      expect(selected).toHaveClass(
        "border-l-2",
        "border-fg-brand-primary_alt",
        "text-brand-secondary",
      );
    }
  });

  it("changes only the text colour of a hovered, unselected tab: no line, not the selected colour", () => {
    renderTabs(orientation);
    const other = screen.getByRole("tab", { name: "Changes" });
    hover(other);
    expect(other).toHaveAttribute("data-hovered", "true");
    expect(other).toHaveClass("text-secondary");
    expect(other).not.toHaveClass("border-fg-brand-primary_alt");
    expect(other).not.toHaveClass("text-brand-secondary");
  });

  it("leaves the selected tab as it is when the pointer rests on it", () => {
    renderTabs(orientation);
    const selected = screen.getByRole("tab", { name: "Overview" });
    hover(selected);
    if (orientation === "horizontal") {
      expectSelectedUnderline(selected);
    } else {
      expect(selected).toHaveClass("border-fg-brand-primary_alt", "text-brand-secondary");
    }
    expect(selected).not.toHaveClass("text-secondary");
  });
});

it("offsets horizontal underline focus rings outward and keeps vertical rings inset", () => {
  const focusByKeyboard = (tab: HTMLElement) => {
    fireEvent.keyDown(document.body, { key: "Tab" });
    act(() => {
      tab.focus();
    });
  };

  const first = renderTabs("horizontal");
  const horizontalTab = screen.getByRole("tab", { name: "Overview" });
  focusByKeyboard(horizontalTab);
  expect(horizontalTab).toHaveAttribute("data-focus-visible", "true");
  expect(horizontalTab).toHaveClass("outline-2", "outline-offset-2");
  expect(horizontalTab).not.toHaveClass("-outline-offset-2");
  first.unmount();

  renderTabs("vertical");
  const verticalTab = screen.getByRole("tab", { name: "Overview" });
  focusByKeyboard(verticalTab);
  expect(verticalTab).toHaveAttribute("data-focus-visible", "true");
  expect(verticalTab).toHaveClass("outline-2", "-outline-offset-2");
  expect(verticalTab).not.toHaveClass("outline-offset-2");
});
