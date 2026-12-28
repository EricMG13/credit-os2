import { render, screen } from "@testing-library/react";
import { Tab, TabList, TabPanel, Tabs } from "./tabs";

it("draws the selected underline only on the Motion marker", () => {
  render(
    <Tabs defaultSelectedKey="overview">
      <TabList aria-label="Sections">
        <Tab id="overview">Overview</Tab>
        <Tab id="changes">Changes</Tab>
      </TabList>
      <TabPanel id="overview">First</TabPanel>
      <TabPanel id="changes">Second</TabPanel>
    </Tabs>,
  );

  const selected = screen.getByRole("tab", { selected: true });
  expect(selected).not.toHaveClass("border-fg-brand-primary_alt");
  expect(selected).toHaveClass("border-b-transparent", "text-brand-secondary");
  expect(selected.querySelector("[data-motion]")).toHaveClass(
    "border-fg-brand-primary_alt",
    "forced-colors:border-[Highlight]",
  );
});
