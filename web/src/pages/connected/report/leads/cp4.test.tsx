import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { LegalLead } from "./cp4";
import { leadProps, markdownHandoff, tableLineOf } from "./lead.fixture";
import { legalPage } from "./legal.fixture";
import { sectionsOf } from "./markdown.fixture";
import { headerRegion, regionNamed } from "../regionQueries";

afterEach(cleanup);

const handoff = (markdown: string, output: Record<string, unknown> = {}) =>
  markdownHandoff("CP-4", markdown, output);
const lineOf = tableLineOf;

const GAP = "Not supplied: not assessable, no executed governing document available";
const ENTITY_GAP =
  "Not supplied: guarantor exhibit, guarantee and collateral agreement and indentures absent, so no edge with applicable document and jurisdiction can be drawn";
const RANK_GAP =
  "Not supplied: intercreditor agreement referenced but absent; no payment-rank, security-rank, enforcement-control, standstill or release edge can be drawn";

// The real blocked CP-4 of the TransDigm FY2024 reference run (outdated evidence, shape only:
// apps/issuer-library/fixtures/shape-key.json and reviews/2026-11-12-module-output-adversarial).
const BLOCKED = `## Findings

### Bottom line

Not assessable: no executed governing document available. The source set holds no executed credit agreement, amendment, guarantee or indenture, and the filing's summaries cannot be used in this transport.

The filing summarises 7.25x net leverage and 5.00x secured net debt incurrence conditions and a springing 7.50x revolver test above 40% usage of USD 364 million.

### Chart data: covenant headroom

| Test | Threshold | Current | Headroom | Direction | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- |
| ${GAP} | ${GAP} | ${GAP} | ${GAP} | ${GAP} | x (net debt to trailing four-quarter EBITDA As Defined) | The filing summarises a springing 7.50x revolver test; not established for this run and not a compliance opinion |

### Map: legal entities

| From | Relationship | Edge type | To | Evidence |
| --- | --- | --- | --- | --- |
| ${ENTITY_GAP} | ${ENTITY_GAP} | ${ENTITY_GAP} | ${ENTITY_GAP} | ${ENTITY_GAP} |

### Map: intercreditor

| From | Relationship | Edge type | To | Evidence |
| --- | --- | --- | --- | --- |
| ${RANK_GAP} | ${RANK_GAP} | ${RANK_GAP} | ${RANK_GAP} | ${RANK_GAP} |
`;

const reasonOf = (cell: string) => cell.replace("Not supplied: ", "");

function blockedEntry() {
  return handoff(BLOCKED, {
    chartGaps: [
      {
        title: "Covenant headroom",
        table: lineOf(BLOCKED, "Chart data: covenant headroom"),
        gap: reasonOf(GAP),
      },
    ],
    maps: [
      {
        name: "legal entities",
        table: lineOf(BLOCKED, "Map: legal entities"),
        gap: reasonOf(ENTITY_GAP),
      },
      {
        name: "intercreditor",
        table: lineOf(BLOCKED, "Map: intercreditor"),
        gap: reasonOf(RANK_GAP),
      },
    ],
  });
}

// The synthetic proof handoff (proof/handoffs/CP-4.md), rows copied, with a T4C.5 built from the
// CP-4 method's header (docs/reuse/selected-methods/skills/CP-4).
const SYNTHETIC = `## Findings

### Bottom line

The synthetic issuer shows one observed item.

### Chart data: covenant headroom

| Test | Threshold | Current | Headroom | Direction | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- |
| Net leverage | 5.0 | 4.2 | 0.8x | Passes at or below | x | Synthetic. |
| Interest cover | 2.0 | 2.6 | 0.6x | Passes at or above | x | Synthetic. |
| Minimum liquidity | 100 | Not supplied: not stated | Not supplied: no current | Passes at or above | US$m | Synthetic. |

### Map: legal entities

| From | Relationship | Edge type | To | Evidence |
| --- | --- | --- | --- | --- |
| Synthetic A | Synthetic link | Ownership | Synthetic B | Synthetic p.1 |

### Map: intercreditor

| From | Relationship | Edge type | To | Evidence |
| --- | --- | --- | --- | --- |
| Synthetic A | Synthetic link | Payment rank | Synthetic B | Synthetic p.1 |

### T4C.5 — Baskets and capacity

| Capacity Type | Basket / Test | Formula | Conditions | Current Input | Usage | Estimated Capacity | Remaining Capacity | Status | Severity | Risk Mechanic | Credit Implication | Evidence ID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Debt | General debt basket | Greater of USD 500 million and 50% of EBITDA | None | Not stated | Not stated | Greater of USD 500 million and 50% of EBITDA | Unclear | Available | Medium | Priming | Dilutes recovery | E-4 |
`;

function synthetic() {
  return handoff(SYNTHETIC, {
    charts: [
      {
        title: "Covenant headroom",
        table: lineOf(SYNTHETIC, "Chart data: covenant headroom"),
        kind: "bullet",
        label: [0],
        threshold: 1,
        current: 2,
        headroom: 3,
        direction: 4,
        unit: "",
        columns: [1, 2],
      },
    ],
    maps: [
      { name: "legal entities", table: lineOf(SYNTHETIC, "Map: legal entities"), gap: null },
      { name: "intercreditor", table: lineOf(SYNTHETIC, "Map: intercreditor"), gap: null },
    ],
  });
}

const region = (name: string) => within(regionNamed(name)); // G-6

it("holds the fixed slots and withholds the blocked module's threshold and maps", () => {
  render(legalPage(blockedEntry()));
  expect(
    within(headerRegion("Legal & covenants")).getAllByText(
      /no executed governing document available/, // G-6
    ).length,
  ).toBeGreaterThan(0);
  // G-6: slots that read nothing draw no card.
  for (const name of ["Covenant headroom", "Structure"])
    // G-13
    expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
  expect(document.querySelector("[data-threshold]")).toBeNull();
});

it("shares the x scale across tested ratios and leaves the money floor outside it", () => {
  const { container } = render(legalPage(synthetic()));
  const tile = region("Covenant headroom");
  const rows = within(tile.getByRole("list", { name: "Covenant tests" })).getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(within(rows[0] as HTMLElement).getByText("4.20x")).toBeVisible();
  expect(within(rows[0] as HTMLElement).getByText("5.00x")).toBeVisible();
  expect(within(rows[0] as HTMLElement).getByText(/Headroom 0.8x/)).toBeVisible();
  expect(rows[0]?.querySelector("[data-threshold]")).toHaveStyle({ left: "100%" });
  expect(rows[1]?.querySelector("[data-threshold]")).toHaveStyle({ left: "40%" });
  const other = within(tile.getByRole("list", { name: "Tests outside the x ladder" }));
  expect(other.getByText("$100m")).toBeVisible();
  expect(other.getByText("–")).toBeVisible();
  expect(container.querySelector("[data-reported-net-leverage]")).toBeNull();
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  expect(tile.getByRole("cell", { name: "Not supplied: not stated" })).toBeVisible();
  expect(tile.getByRole("cell", { name: "$m" })).toBeVisible();
  expect(tile.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
    "Test",
    "Threshold",
    "Current",
    "Headroom",
    "Direction",
    "Reporting unit",
    "Basis and limitation",
    "Source",
  ]);
});

function foundation(written: string, basis: string, selected = true) {
  const found = markdownHandoff(
    "CP-1",
    `## Findings

### Coverage data

| Field | Period | Value | Unit | Basis |
|---|---|---|---|---|
| net leverage | FY2024 | ${written} | x | ${basis} |
`,
  );
  return { ...found, selected };
}

it("marks exactly one CP-1 reference and retains the CP-4 tested current", () => {
  const { container } = render(
    legalPage(synthetic(), [
      foundation("6.02", "Pro forma", false),
      foundation("2.25", "Reported"),
    ]),
  );
  const tile = region("Covenant headroom");
  expect(tile.getByText("Reported net lev 2.25x · not the tested ratio")).toBeVisible();
  expect(tile.getByRole("link", { name: "Source for reported net leverage" })).toHaveAttribute(
    "href",
    "/report/run#evidence/run%2FCP-1~h-7",
  );
  expect(tile.getByText("4.20x")).toBeVisible();
  expect(container.querySelectorAll("[data-reported-net-leverage]")).toHaveLength(1);
  expect(container.querySelector("[data-reported-net-leverage]")).toHaveStyle({ left: "45%" });
});

it.each([
  ["6.02", "Pro forma"],
  ["8.4", "Covenant-defined"],
  ["6.02", "Adjusted EBITDA and pro forma debt"],
  ["Not supplied: missing basis", "Reported"],
])("leaves %s on %s off the reported marker", (written, basis) => {
  const { container } = render(legalPage(synthetic(), [foundation(written, basis)]));
  expect(container.querySelector("[data-reported-net-leverage]")).toBeNull();
});

it("preserves an accounting negative in x and an explicit zero outside the x scale", () => {
  const changed = synthetic();
  changed.sections = sectionsOf(
    SYNTHETIC.replace(
      "| 5.0 | 4.2 | 0.8x |",
      "| 5.0x | (12.3) | Not supplied: no headroom stated |",
    ).replace(
      "| Interest cover | 2.0 | 2.6 | 0.6x | Passes at or above | x |",
      "| Fixed charge | 12% | 0 | Not supplied: no headroom stated | Passes at or above | % |",
    ),
  );
  render(legalPage(changed));
  const tile = region("Covenant headroom");
  expect(tile.getByText("–12.30x")).toBeVisible();
  expect(tile.getByText("5.00x")).toBeVisible();
  const rows = within(tile.getByRole("list", { name: "Tests outside the x ladder" }));
  expect(rows.getByText("0.0%")).toBeVisible();
  expect(rows.getByText("12%")).toBeVisible();
  expect(
    tile.getByRole("list", { name: "Covenant tests" }).querySelectorAll("[data-threshold]"),
  ).toHaveLength(1);
});

it("projects the legacy grower without using its floor as available capacity", () => {
  render(legalPage(synthetic()));
  const baskets = region("Baskets and capacity");
  const row = baskets.getByRole("row", { name: /General debt basket/ });
  expect(within(row).getByText("$500m")).toBeVisible();
  expect(within(row).getByText("50.0%")).toBeVisible();
  expect(within(row).getByText("Greater of USD 500 million and 50% of EBITDA")).toBeVisible();
  const unavailable = within(row).getAllByText("Value not available");
  expect(unavailable).toHaveLength(3);
  for (const reason of unavailable) expect(reason).toHaveClass("sr-only");
  expect(within(row).queryByText("E-4")).toBeNull();
});

it("draws typed basket facts and keeps stated zero distinct from an unknown usage", () => {
  const typed = markdownHandoff(
    "CP-4",
    `## Findings

### Covenant baskets

| Basket | Type | Floor | Share of EBITDA | Ratio test | Estimated Capacity | Usage |
|---|---|---|---|---|---|---|
| General debt basket | Grower | 250 USD million | 10% | Secured leverage at or below 4.75x | 0 USD million | Not supplied: allocation ledger |
`,
  );
  render(legalPage(typed));
  const table = region("Baskets and capacity");
  expect(table.getByText("$250m")).toBeVisible();
  expect(table.getByText("10.0%")).toBeVisible();
  expect(table.getByText("Secured leverage at or below 4.75x")).toBeVisible();
  expect(table.getByText("$0m")).toBeVisible();
  const unavailable = table.getByText("Value not available");
  expect(unavailable).toHaveClass("sr-only");
  expect(unavailable.parentElement).toHaveTextContent("–Value not available");
  expect(table.queryByText("allocation ledger")).toBeNull();
});

it("keeps the slot order with and without published baskets, thresholds and maps", () => {
  for (const entry of [synthetic(), handoff("## Findings\n\n### Bottom line\n\nThin.\n")]) {
    render(legalPage(entry));
    // G-6: only the cards a handoff fills are drawn, each in its declared place.
    const names = [
      "Covenant headroom",
      "Baskets and capacity",
      "Structure", // G-13
      "Legal dates",
      "Statements and records",
    ].filter((name) => screen.queryAllByRole("region", { name }).length > 0); // G-6
    const slots = names.map((name) => regionNamed(name)); // G-6
    for (const [at, slot] of slots.entries()) {
      const next = slots[at + 1];
      if (next)
        expect(slot.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    cleanup();
  }
});

it("keeps the withheld headroom table accessible as written", () => {
  const made = synthetic();
  made.output.charts = [];
  render(legalPage(made));
  const tile = region("Covenant headroom");
  expect(tile.getByText("This page could not draw this table.")).toBeVisible();
  expect(tile.getByRole("link", { name: "Source for Covenant headroom" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  const toggle = tile.getByRole("button", { name: "The table as written" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(tile.queryByRole("cell", { name: "0.8x" })).toBeNull();
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(tile.getByRole("cell", { name: "0.8x" })).toBeInTheDocument();
});

// LOW 4: a "Capital structure" section the card did not draw as a table stays unclaimed.
it("claims the Capital structure section only when its table was drawn", () => {
  const made = synthetic();
  const section = {
    heading: "Capital structure",
    level: 3,
    line: 777,
    blocks: [
      {
        type: "table" as const,
        line: 778,
        headers: ["Item", "Value"],
        rows: [{ line: 779, cells: ["Observed", "1"] }],
      },
    ],
  };
  made.sections.push(section);
  const read = () =>
    LegalLead.slots?.find(({ id }) => id === "structure")?.read(leadProps(made))?.sectionLines;
  expect(read()).toContain(section.line);
  section.blocks = [];
  expect(read()).not.toContain(section.line);
});

// M2: a map row with a stated gap is drawn as a dash with its reason, and the card is marked gap.
it("draws a map row with a gap cell as a dash with its reason and marks the card gap", () => {
  const made = synthetic();
  const table = made.sections
    .flatMap((section) => section.blocks)
    .find((block) => block.type === "table" && block.headers.includes("Edge type"));
  if (table?.type !== "table") throw new Error("no map table");
  table.rows.push({
    line: 900,
    cells: ["Synthetic A", "link", "Payment rank", "Not supplied: lender not named", "p"],
  });
  render(legalPage(made));
  const chain = within(regionNamed("Structure")).getByRole("list", { name: "Entity chain" });
  const item = within(chain)
    .getAllByRole("listitem")
    .find(
      (candidate) =>
        candidate.textContent.includes("Payment rank") && candidate.textContent.includes("–"),
    );
  expect(item).toBeDefined();
  expect(item?.textContent).toContain("Synthetic A");
  expect(within(item as HTMLElement).getAllByRole("button").length).toBeGreaterThan(0);
  expect(
    LegalLead.slots?.find(({ id }) => id === "structure")?.read(leadProps(made))?.indicator,
  ).toBe("gap");
});

// G-13 (replaces colour-signal-build R2/C6's swatches and legend): the Structure card draws each
// link as a pastel connector holding its edge-type word, one role per distinct word.
it("draws each edge type as its own pastel connector in the Structure card", () => {
  // G-13
  const deep = SYNTHETIC.replace(
    "| Synthetic A | Synthetic link | Payment rank | Synthetic B | Synthetic p.1 |\n\n### T4C.5",
    "| Synthetic A | Synthetic link | Payment rank | Synthetic B | Synthetic p.1 |\n| Synthetic B | Second link | Security rank | Synthetic C | Synthetic p.2 |\n\n### T4C.5",
  );
  const made = synthetic();
  made.sections = sectionsOf(deep);
  render(legalPage(made));
  const chain = within(regionNamed("Structure")).getByRole("list", { name: "Entity chain" }); // G-13
  const links = within(chain)
    .getAllByRole("listitem")
    .map((item) => item.textContent);
  expect(links).toEqual([
    "Synthetic AOwnershipSynthetic BSynthetic link", // G-13 round 3
    "Synthetic APayment rankSynthetic BSynthetic link", // G-13 round 3
    "Synthetic BSecurity rankSynthetic CSecond link", // G-13 round 3
  ]);
  const roles = ["Ownership", "Payment rank", "Security rank"].map(
    (word) => within(chain).getByText(word).parentElement?.className,
  );
  expect(new Set(roles).size).toBe(3);
});

// G-13 round 3: the Structure card draws each link's Relationship, and claims map sections by the
// rows it drew.
const structureSlot = (made: ReturnType<typeof synthetic>) =>
  LegalLead.slots?.find(({ id }) => id === "structure")?.read(leadProps(made));

it("draws each link's Relationship words after the To part", () => {
  render(legalPage(synthetic()));
  const card = regionNamed("Structure");
  const chain = within(card).getByRole("list", { name: "Entity chain" });
  expect(
    within(chain)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "Synthetic AOwnershipSynthetic BSynthetic link",
    "Synthetic APayment rankSynthetic BSynthetic link",
  ]);
  expect(within(card).getAllByText("Synthetic link")).toHaveLength(2);
});

it("gives each stated link row a trace control to its own line", () => {
  const made = synthetic();
  render(legalPage(made));
  const chain = within(regionNamed("Structure")).getByRole("list", { name: "Entity chain" });
  const lines = within(chain)
    .getAllByRole("listitem")
    .map((item) => within(item).getAllByRole("link"));
  for (const links of lines) expect(links).toHaveLength(1);
  const hrefs = lines.map(([link]) => link?.getAttribute("href"));
  expect(new Set(hrefs).size).toBe(2);
});

it("draws a dash with the reason for a Not supplied Relationship and marks the card gap", () => {
  const made = synthetic();
  const table = made.sections
    .flatMap((section) => section.blocks)
    .find((block) => block.type === "table" && block.headers.includes("Edge type"));
  if (table?.type !== "table") throw new Error("no map table");
  const [row] = table.rows;
  if (!row) throw new Error("no row");
  row.cells[1] = "Not supplied: terms not read";
  render(legalPage(made));
  const chain = within(regionNamed("Structure")).getByRole("list", { name: "Entity chain" });
  const [item] = within(chain).getAllByRole("listitem");
  expect(item?.textContent).toContain("–");
  // G-13 Low: exactly one trace control (the row Trace); the written reason stays reachable
  const controls = within(item as HTMLElement).queryAllByRole("button"); // G-13 Low
  expect(controls).toHaveLength(0); // G-13 Low
  expect(within(item as HTMLElement).getAllByRole("link")).toHaveLength(1); // G-13 Low
  expect(within(item as HTMLElement).getByText(/terms not read/)).toBeInTheDocument(); // G-13 Low
  expect(structureSlot(made)?.indicator).toBe("gap");
});

// G-13 Low: the status word is kept; it is in the mark's screen-reader text.
it("keeps the status word of a Not applicable Relationship", () => {
  const made = synthetic();
  const table = made.sections
    .flatMap((section) => section.blocks)
    .find((block) => block.type === "table" && block.headers.includes("Edge type"));
  if (table?.type !== "table") throw new Error("no map table");
  const [row] = table.rows;
  if (!row) throw new Error("no row");
  row.cells[1] = "Not applicable: no intercreditor";
  render(legalPage(made));
  const chain = within(regionNamed("Structure")).getByRole("list", { name: "Entity chain" });
  const [item] = within(chain).getAllByRole("listitem");
  expect(within(item as HTMLElement).getByText(/Not applicable/)).toBeInTheDocument();
  expect(within(item as HTMLElement).getByText(/no intercreditor/)).toBeInTheDocument();
});

it("does not claim a map section whose table lacks the Edge type column", () => {
  const made = synthetic();
  const proof = structureSlot(made)?.sectionLines ?? [];
  const maps = made.sections.filter(({ heading }) => heading.startsWith("Map: "));
  expect(maps.length).toBeGreaterThanOrEqual(2);
  for (const { line } of maps) expect(proof).toContain(line);
  const stray = {
    heading: "Map: legal entities",
    level: 3,
    line: 888,
    blocks: [
      {
        type: "table" as const,
        line: 889,
        headers: ["From", "Relationship", "To"],
        rows: [{ line: 890, cells: ["Synthetic A", "Synthetic link", "Synthetic B"] }],
      },
    ],
  };
  made.sections.push(stray);
  expect(structureSlot(made)?.sectionLines).not.toContain(stray.line);
});

// The stated gap tile traces to the gap's table line when it names one, and has no trace without.
it.each([
  ["with a gap table line", true],
  ["without a gap table line", false],
])("draws covenant headroom as a stated gap %s", (_name, traced) => {
  const made = handoff(SYNTHETIC, {
    chartGaps: [
      {
        title: "Covenant headroom",
        table: traced ? lineOf(SYNTHETIC, "Chart data: covenant headroom") : undefined,
        gap: "no executed governing document available",
      },
    ],
  });
  render(legalPage(made));
  const tile = region("Covenant headroom");
  expect(tile.getByText("No executed governing document available")).toBeVisible();
  const trace = tile.queryByRole("link", { name: "Source for Covenant headroom" });
  if (traced) expect(trace).toHaveAttribute("href", expect.stringContaining("#evidence/"));
  else expect(trace).toBeNull();
});
