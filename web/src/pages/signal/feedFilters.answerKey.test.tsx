import { fireEvent, screen, within } from "@testing-library/react";
import { page, show } from "./test-helpers";

const HEADLINES = [
  "Corvane Packaging to close two plants as volumes fall",
  "Competition authority opens in-depth review of Tessaly Telecom's tower sale",
  "Northgate Ratings downgrades Halvorsen Marine to B+",
  "Brightwell Foods extends its term loan by three years",
];
const FRESHNESS = "Sources checked 6 min ago · 1 source failing";
const MARKETS = [
  "All markets",
  "Leveraged Loans",
  "High Yield Bonds",
  "Investment Grade",
  "CLOs",
  "Private Credit",
  "Rates & Macro",
  "Primary Issuance",
  "Distressed & LME",
];

const filters = (expanded: boolean) =>
  page().getByRole("button", { name: "Filters", expanded });
const headlines = () =>
  page()
    .getAllByRole("article")
    .map((article) => within(article).getByRole("heading", { level: 2 }).textContent);
const market = () => within(page().getByLabelText("Market filter"));

function immediateChoices(label: string) {
  const control = within(page().getByLabelText(label));
  return ["tab", "button", "radio"].flatMap((role) => control.queryAllByRole(role)).length;
}

it("provides compact primary choices and keeps extended filters closed in a populated feed", () => {
  show("/signal/main/feed/for-you");

  expect(headlines()).toEqual(HEADLINES);
  expect(page().getByText(FRESHNESS)).toBeVisible();
  expect(page().getByRole("textbox", { name: "Search stories" })).toBeVisible();
  expect.soft(immediateChoices("Kind of story")).toBeLessThan(6);
  expect.soft(immediateChoices("Time window")).toBeLessThan(7);
  expect.soft(page().queryByText("CLOs", { exact: true })).not.toBeInTheDocument();
  expect(filters(false)).toBeVisible();
});

it("keeps the active market when closing Filters and restores the unfiltered stories on clear", () => {
  show("/signal/main/feed/for-you");

  fireEvent.click(filters(false));
  expect(filters(true)).toBeVisible();
  for (const label of MARKETS) expect(market().getByText(label, { exact: true })).toBeVisible();

  fireEvent.click(market().getByText("CLOs", { exact: true }));
  expect(page().getByRole("heading", { name: "No matching stories" })).toBeVisible();
  fireEvent.click(filters(true));
  expect(filters(false)).toBeVisible();
  expect(page().getByText(/\bCLOs\b/)).toBeVisible();
  expect(page().getByRole("heading", { name: "No matching stories" })).toBeVisible();
  expect(page().queryByRole("article")).not.toBeInTheDocument();
  expect(page().getByText(FRESHNESS)).toBeVisible();

  fireEvent.click(filters(false));
  fireEvent.click(market().getByText("All markets", { exact: true }));
  expect(headlines()).toEqual(HEADLINES);
});

it("uses the same Filters disclosure in the no-approved-sources feed", () => {
  show("/signal/no-sources/feed/latest");

  expect(page().getByText("No approved sources yet")).toBeVisible();
  expect(page().getByText("Sources not checked yet")).toBeVisible();
  expect(page().queryByRole("article")).not.toBeInTheDocument();
  expect(page().queryByText("CLOs", { exact: true })).not.toBeInTheDocument();
  fireEvent.click(filters(false));
  expect(filters(true)).toBeVisible();
  const clos = market().getByText("CLOs", { exact: true });
  expect(clos.closest("button, option")).toBeDisabled();
  expect(screen.getByText("No approved sources yet")).toBeVisible();
});
