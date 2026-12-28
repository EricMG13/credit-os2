import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { type IProjectionNode, visualElementStore } from "motion/react";
import { SPRING } from "@/motion/tokens";
import { Tab, TabList, TabPanel, Tabs } from "./tabs";

function UnderlineTabs({ label }: { label: string }) {
  return (
    <Tabs defaultSelectedKey="overview">
      <TabList aria-label={label}>
        <Tab id="overview">Overview</Tab>
        <Tab id="changes">Changes</Tab>
      </TabList>
      <TabPanel id="overview">First view</TabPanel>
      <TabPanel id="changes">Second view</TabPanel>
    </Tabs>
  );
}

function underlineId(list: HTMLElement, tab: HTMLElement) {
  const markers = list.querySelectorAll<HTMLElement | SVGElement>("[data-motion]");
  expect(markers, "one Motion underline in the selected tab").toHaveLength(1);
  const marker = markers.item(0);
  expect(tab).toContainElement(marker);
  expect(marker).toHaveAttribute("aria-hidden", "true");
  expect(marker.tabIndex).toBe(-1);
  const visual = visualElementStore.get(marker);
  const id = (visual?.projection as IProjectionNode | undefined)?.options.layoutId;
  expect(id).toMatch(/./u);
  const transition = visual?.getProps().transition as Record<string, unknown> | undefined;
  expect(transition?.layout ?? transition?.default ?? transition).toMatchObject(SPRING);
  return id;
}

it("scopes each underline to its tablist and preserves manual keyboard selection", () => {
  render(
    <>
      <UnderlineTabs label="Report panes" />
      <UnderlineTabs label="Comparison panes" />
    </>,
  );
  const list = screen.getByRole("tablist", { name: "Report panes" });
  const otherList = screen.getByRole("tablist", { name: "Comparison panes" });
  const overview = within(list).getByRole("tab", { name: "Overview", selected: true });
  const changes = within(list).getByRole("tab", { name: "Changes", selected: false });
  const other = within(otherList).getByRole("tab", { name: "Overview", selected: true });
  expect(within(list).getAllByRole("tab")).toEqual([overview, changes]);
  expect([overview.tabIndex, changes.tabIndex]).toEqual([0, -1]);
  act(() => {
    overview.focus();
  });
  fireEvent.keyDown(overview, { key: "ArrowRight" });
  expect(changes).toHaveFocus();
  expect(overview).toHaveAttribute("aria-selected", "true");

  const id = underlineId(list, overview);
  const otherId = underlineId(otherList, other);
  expect(otherId).not.toBe(id);
  fireEvent.keyDown(changes, { key: "Enter" });
  fireEvent.keyUp(changes, { key: "Enter" });
  expect(changes).toHaveAttribute("aria-selected", "true");
  expect([overview.tabIndex, changes.tabIndex]).toEqual([-1, 0]);
  expect(screen.getByRole("tabpanel", { name: "Changes" })).toHaveTextContent("Second view");
  expect(underlineId(list, changes)).toBe(id);
  expect(underlineId(otherList, other)).toBe(otherId);
});
