// Whole-branch findings L4 and I1: each feed kind control and Settings tab identifies its
// results region, and an issue's data id is not a DOM id.
import { act, screen, waitFor, within } from "@testing-library/react";
import { chooseFeedOption, show } from "./test-helpers";

const selected = () => {
  const tab = screen.getAllByRole("tab").find((t) => t.getAttribute("aria-selected") === "true");
  if (tab === undefined) throw new Error("a tab is selected");
  return tab;
};
/** The panel the selected tab names: it exists, is a tabpanel, and is labelled by that tab. */
function panelOf(tab: HTMLElement): HTMLElement {
  const id = tab.getAttribute("aria-controls");
  const panel = id === null ? null : document.getElementById(id);
  if (panel === null) throw new Error("the selected tab names a panel that is on the page");
  expect(panel).toHaveAttribute("role", "tabpanel");
  expect(panel).toHaveAttribute("aria-labelledby", tab.id);
  return panel;
}

const kind = () => screen.getByRole("combobox", { name: "Kind of story" });
const results = () => {
  const region = screen.getByRole("region", { name: "Feed results" });
  expect(region.id).not.toBe("");
  expect(kind()).toHaveAttribute("aria-controls", region.id);
  return within(region);
};

describe("the feed kind control names its results region", () => {
  it("holds the filtered stories in the region the control identifies", () => {
    show("/signal/main/feed/for-you");
    expect(results().getAllByRole("article").length).toBeGreaterThan(0);
  });

  it("shows only regulator stories in that region after choosing Regulatory cases", () => {
    show("/signal/main/feed/for-you");
    chooseFeedOption("Kind of story", "Regulatory cases");
    expect(kind()).toHaveDisplayValue("Regulatory cases");
    const panel = results();
    expect(panel.getByRole("heading", { level: 2, name: /Tessaly Telecom/ })).toBeInTheDocument();
    expect(panel.queryByRole("heading", { level: 2, name: /Corvane/ })).toBeNull();
  });

  it("holds the no-match and empty states in the same named region", () => {
    show("/signal/main/feed/for-you");
    chooseFeedOption("Kind of story", "Research");
    expect(results().getByRole("heading", { name: "No stories of this kind here" })).toBeVisible();
  });

  it("leaves the search and kind controls outside the results region", () => {
    show("/signal/main/feed/for-you");
    expect(results().queryByRole("textbox", { name: "Search stories" })).toBeNull();
    expect(results().queryByRole("combobox", { name: "Kind of story" })).toBeNull();
  });
});

describe("Settings' section tabs have a panel", () => {
  it("holds the section in the panel the selected tab names", () => {
    show("/signal/main/settings/topics");
    const tab = selected();
    expect(tab).toHaveTextContent("Topics");
    expect(within(panelOf(tab)).getByText("Shipping")).toBeInTheDocument();
  });

  it("draws a reader's three sections, and the panel of the one chosen", () => {
    show("/signal/reader/settings/notifications");
    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(selected()).toHaveTextContent("Notifications");
    expect(panelOf(selected())).toBeInTheDocument();
  });

  it("keeps the named panel after the section changes within one mount", async () => {
    show("/signal/main/settings/topics");
    act(() => {
      window.location.hash = "#/signal/main/settings/notifications";
    });
    await waitFor(() => {
      expect(selected()).toHaveTextContent("Notifications");
    });
    const tab = selected();
    expect(document.querySelectorAll('[role="tabpanel"]')).toHaveLength(1);
    panelOf(tab);
  });

  it("selects no tab and names no panel for a section that does not exist", () => {
    show("/signal/main/settings/nowhere");
    expect(
      screen.getAllByRole("tab").every((t) => t.getAttribute("aria-selected") === "false"),
    ).toBe(true);
    expect(screen.queryByRole("tabpanel")).toBeNull();
    expect(screen.getByText("No such settings section")).toBeInTheDocument();
  });

  it("selects no tab for a section a reader may not open, and says so", () => {
    show("/signal/reader/settings/sources");
    expect(screen.queryByRole("tabpanel")).toBeNull();
    expect(screen.getByText("This section is for writers")).toBeInTheDocument();
  });
});

describe("I1: an issue heading carries its id as data, not as a DOM id", () => {
  it("marks the heading with a data attribute and leaves the id attribute off", () => {
    show("/signal/ai-on/digest/weekly-brief");
    const title = document.querySelector('[data-issue="week-6-nov"]');
    expect(title?.tagName).toBe("H3");
    expect(document.getElementById("week-6-nov")).toBeNull();
  });
});
