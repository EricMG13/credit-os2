// D-WRP1-018, owner D212: one neutral lane unless the handoff states a side. The operating map's
// fixed shape (From, Relationship, Edge type, To, Evidence) has no field that states one.
import { cleanup, render, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { regionNamed } from "../regionQueries";
import { tableSection } from "./lead.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

const MAP = ["From", "Relationship", "Edge type", "To", "Evidence"];

// Shaped like a real producer: the TransDigm FY2024 retained replay 20261125-162721-01, whose
// nodes, relationship clauses and edge types are kept in web/src/pages/kitTransDigmData.ts.
const TRANSDIGM = [
  [
    "Proprietary installed components",
    "Generate aftermarket consumption over aircraft life",
    "Management Language",
    "Repeat replacement demand",
    "p.4",
  ],
  [
    "Repeat replacement demand",
    "Supports debt-service resilience",
    "Analyst Interpretation",
    "Cash-flow durability",
    "p.4",
  ],
  [
    "Certification requirements",
    "Delay substitution of suppliers and inputs",
    "Documentary Fact",
    "Supply continuity dependency",
    "p.10",
  ],
  [
    "Supply continuity dependency",
    "Disruption can delay shipments and cash receipts",
    "Analyst Interpretation",
    "Cash-flow volatility",
    "p.10",
  ],
];

/** The operating-model card of the CP-1A module page for this map. */
function draw(rows: string[][]) {
  const section = tableSection("Map: operating model to credit", table(30, MAP, rows));
  const made = entry("CP-1A", [], [section]);
  made.output.maps = [{ name: "operating model to credit", table: 30, gap: null }];
  render(modulePage(made, "CP-1A", "Business & governance"));
  return within(regionNamed("Operating model to credit"));
}

it("F-WRP1-026 operating model > the card states no side for any path", () => {
  const card = draw(TRANSDIGM);
  expect(card.queryByRole("region", { name: "Supports credit" })).toBeNull();
  expect(card.queryByRole("region", { name: "Pressures credit" })).toBeNull();
  expect(card.queryByText(/supports credit|pressures credit|for this lane/i)).toBeNull();
  const lane = within(card.getByRole("region", { name: "Operating paths" }));
  expect(lane.getByRole("heading", { name: "Operating paths" })).toBeVisible();
  expect(lane.getByText("Cash-flow durability")).toBeVisible();
  expect(lane.getByText("Cash-flow volatility")).toBeVisible();
  expect(
    lane.getByRole("link", { name: "Source for Supports debt-service resilience" }),
  ).toBeVisible();
});

it("F-WRP1-026 operating model > the wording of a relationship does not decide what is drawn", () => {
  const [first = []] = TRANSDIGM;
  const card = draw([
    first,
    [
      "Repeat replacement demand",
      "Does not support credit resilience",
      "Analyst Interpretation",
      "Unclassified result",
      "p.7",
    ],
  ]);
  const lane = within(card.getByRole("region", { name: "Operating paths" }));
  expect(lane.getByText("Unclassified result")).toBeVisible();
  expect(lane.getByText("Does not support credit resilience")).toBeVisible();
});

it("F-WRP1-026 operating model > only a path that ends the map fills the credit effect column", () => {
  const [first = [], second = []] = TRANSDIGM;
  const card = draw([
    first,
    second,
    [
      "Cash-flow durability",
      "Funds scheduled amortisation",
      "Analyst Interpretation",
      "Debt reduction",
      "p.8",
    ],
  ]);
  const lane = within(card.getByRole("region", { name: "Operating paths" }));
  expect(lane.getByText("Debt reduction")).toBeVisible();
  expect(lane.queryByText("Proprietary installed components")).toBeNull();
  const rest = within(card.getByRole("list", { name: "Operating model to credit" }));
  expect(rest.getByText("Proprietary installed components")).toBeVisible();
});

it("F-WRP1-026 operating model > a map with no two-edge path draws no empty lane", () => {
  const [first = []] = TRANSDIGM;
  const card = draw([first]);
  expect(card.queryByRole("region", { name: "Operating paths" })).toBeNull();
  expect(card.queryByText(/for this lane/i)).toBeNull();
  const rest = within(card.getByRole("list", { name: "Operating model to credit" }));
  expect(rest.getByText("Repeat replacement demand")).toBeVisible();
});
