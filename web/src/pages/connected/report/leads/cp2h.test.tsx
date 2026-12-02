import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { bottomLine, EVENT_HEADERS, tableSection } from "./lead.fixture";
import { ratingsPage } from "./ratings.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

// Independent contract examples for the trigger table and rating register.
const TRIGGERS = [
  "Agency",
  "Trigger",
  "Threshold",
  "Current",
  "Direction",
  "Reporting unit",
  "Basis and limitation",
];
const REGISTER = [
  "agency",
  "issuer/instrument",
  "rating",
  "outlook/watch",
  "effective date",
  "source",
  "locator",
  "status",
  "Notches to next trigger",
];

function ratings(options: { triggers?: string[][]; register?: string[][]; gap?: string } = {}) {
  const made = entry(
    "CP-2H",
    options.triggers
      ? [
          {
            title: "Rating triggers",
            table: 5,
            label: [0, 1],
            threshold: 2,
            current: 3,
            direction: 4,
          },
        ]
      : [],
    [
      ...(options.triggers
        ? [tableSection("Chart data: rating triggers", table(5, TRIGGERS, options.triggers))]
        : []),
      ...(options.register
        ? [
            {
              heading: "T2R.1 Rating evidence register",
              level: 4,
              line: 29,
              blocks: [table(30, REGISTER, options.register)],
            },
          ]
        : []),
    ],
  );
  if (options.gap)
    made.output.chartGaps = [{ title: "Rating triggers", table: 5, gap: options.gap }];
  return made;
}

const TRIGGER_ROWS = [
  ["Synthetic Agency A", "Net leverage", "6.5", "6.1", "Passes at or below", "x", "Synthetic."],
  [
    "Synthetic Agency A",
    "Interest cover",
    "Not supplied: cover not split",
    "3.2",
    "Passes at or above",
    "x",
    "Synthetic.",
  ],
  ["Synthetic Agency B", "FFO / debt", "10", "12", "Passes at or above", "%", "Synthetic."],
];
const REGISTER_ROWS = [
  [
    "Synthetic Agency A",
    "Synthetic Issuer",
    "BB-",
    "Negative watch",
    "2025-06-30",
    "Release",
    "p.1",
    "Current",
    "1",
  ],
  [
    "Synthetic Agency B",
    "Synthetic Notes",
    "Ba3",
    "Stable",
    "2025-05-01",
    "Release",
    "p.2",
    "Current",
    "0",
  ],
];

const TITLES = [
  "Rating register",
  "Rating triggers",
  "Rating dates",
  "Findings",
  "Statements and records",
];
// G-6: a chart card names its region beside its tile's, so each name is listed once; a slot that
// read nothing draws no card.
const slots = () => [
  ...new Set(
    screen
      .getAllByRole("region")
      .map((region) => region.getAttribute("aria-label"))
      .filter((title) => title !== null && TITLES.includes(title)),
  ),
];

it("draws trigger ladders by agency on the same axis for a shared unit", () => {
  const later = [
    "Synthetic Agency C",
    "Maximum leverage",
    "6.5",
    "9.1",
    "Passes at or below",
    "x",
    "",
  ];
  render(ratingsPage(ratings({ triggers: [...TRIGGER_ROWS, later] })));
  expect(slots()).toEqual(["Rating triggers", "Statements and records"]); // G-6
  const trigger = within(regionNamed("Rating triggers")); // G-6
  const agencyA = within(trigger.getByRole("group", { name: "Synthetic Agency A" }));
  const agencyB = within(trigger.getByRole("group", { name: "Synthetic Agency B" }));
  const agencyC = within(trigger.getByRole("group", { name: "Synthetic Agency C" }));
  const first = agencyA.getByRole("img", {
    name: /Net leverage: 6.10x against a threshold of 6.50x/,
  });
  const last = agencyC.getByRole("img", {
    name: /Maximum leverage: 9.10x against a threshold of 6.50x/,
  });
  const mark = (node: HTMLElement) =>
    (node.querySelector("[data-threshold]") as HTMLElement).style.left;
  expect(mark(first)).toBe("65%");
  expect(mark(last)).toBe(mark(first));
  expect(first.querySelector("[data-threshold]")?.previousElementSibling).toHaveClass("bg-chart-1");
  expect(
    agencyB.getByRole("img", { name: /FFO \/ debt: 12.0% against a threshold of 10.0%/ }),
  ).toBeVisible();
  expect(agencyA.getByText("Passes at or below")).toBeVisible();
  expect(agencyA.getByRole("link", { name: "Source for Net leverage" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-7$/),
  );
  expect(agencyA.getByText("–")).toBeVisible();
  expect(agencyA.queryByText(/Cover not split|Synthetic\./i)).toBeNull();
  expect(agencyA.getAllByRole("img")).toHaveLength(1);
  fireEvent.click(trigger.getByRole("button", { name: "Table" }));
  expect(trigger.getByRole("cell", { name: "Not supplied: cover not split" })).toBeVisible();
});

it("places agencies in columns with scope, outlook, date and explicitly stated notches", () => {
  render(ratingsPage(ratings({ triggers: TRIGGER_ROWS, register: REGISTER_ROWS })));
  expect(slots()).toEqual(["Rating register", "Rating triggers", "Statements and records"]); // G-6
  const register = within(regionNamed("Rating register")); // G-6
  const agencyA = within(register.getByRole("region", { name: "Synthetic Agency A" }));
  const agencyB = within(register.getByRole("region", { name: "Synthetic Agency B" }));
  for (const word of ["BB-", "Negative watch", "Synthetic Issuer", "30 Jun 2025"])
    expect(agencyA.getByText(word)).toBeVisible();
  expect(agencyA.getByText(/notch to next trigger/)).toHaveTextContent("1 notch to next trigger");
  expect(
    agencyA.getByRole("link", { name: "Source for Synthetic Agency A · Synthetic Issuer" }),
  ).toHaveAttribute("href", expect.stringMatching(/-32$/));
  expect(agencyB.getByText("Ba3")).toBeVisible();
  expect(agencyB.getByText(/notches to next trigger/)).toHaveTextContent(
    "0 notches to next trigger",
  );
  expect(register.getByRole("link", { name: "Source for Rating register" })).toBeVisible();
});

it("keeps superseded and combined secondary ratings out of the agency columns", () => {
  const old = [
    "Synthetic Agency A",
    "Synthetic Issuer",
    "B+",
    "Stable",
    "2024-01-15",
    "Release",
    "p.1",
    "Superseded",
    "",
  ];
  const joint = ["Moody's/S&P", "Loan A", "Ba3 / BB-", "", "", "Release", "p.1", "Secondary", ""];
  render(ratingsPage(ratings({ register: [old, joint, ...REGISTER_ROWS] })));
  const register = within(regionNamed("Rating register")); // G-6
  const agencyA = within(register.getByRole("region", { name: "Synthetic Agency A" }));
  expect(agencyA.getByText("BB-")).toBeVisible();
  expect(agencyA.queryByText("B+")).toBeNull();
  expect(register.queryByRole("region", { name: "Moody's/S&P" })).toBeNull();
  fireEvent.click(register.getByText("Other rating records"));
  expect(register.getByText("B+")).toBeVisible();
  expect(register.getByText("Superseded")).toBeVisible();
  expect(register.getByText("15 Jan 2024")).toBeVisible();
  expect(register.getByText("Ba3 / BB-")).toBeVisible();
  expect(register.getByText("Secondary")).toBeVisible();
  fireEvent.click(register.getByRole("button", { name: "Table" }));
  const raw = register.getAllByRole("row", { name: /^Synthetic Agency A/ })[0];
  expect(raw).toHaveTextContent("2024-01-15");
  expect(raw).toHaveTextContent("Superseded");
  expect(register.getByRole("table")).not.toHaveTextContent(/p\.1|Release/);
});

it("draws a slot card only where the handoff fills it, for a stated gap, absence and a blocked handoff", () => {
  const gap = ratings({ gap: "no agency trigger stated" });
  const { rerender } = render(ratingsPage(gap));
  expect(slots()).toEqual(["Rating triggers", "Statements and records"]); // G-6
  const trigger = within(regionNamed("Rating triggers")); // G-6
  expect(trigger.getByText("Value not available")).toBeVisible();
  expect(trigger.queryByText(/no agency trigger stated/i)).toBeNull();
  fireEvent.click(trigger.getByRole("button", { name: /Sources/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(/no agency trigger stated/i);
  fireEvent.click(screen.getByRole("button", { name: /Close/ }));
  rerender(ratingsPage(ratings()));
  expect(slots()).toEqual(["Statements and records"]); // G-6
  rerender(
    ratingsPage(entry("CP-2H", [], bottomLine("Not assessable: no agency rating was supplied."))),
  );
  expect(slots()).toEqual(["Statements and records"]); // G-6
  expect(screen.queryByRole("img")).toBeNull();
});

it("keeps an unplaced rating date with the exact event trace", () => {
  const made = ratings({ register: REGISTER_ROWS });
  made.sections.push(
    tableSection(
      "Events: Ratings",
      table(80, EVENT_HEADERS, [
        [
          "2025-03-31",
          "day",
          "2025-03-31",
          "Example affirmation",
          "Historical — affirmed",
          "p.1",
          "Rating",
        ],
        ["TBD", "unknown", "—", "Unplaced observation", "Historical — observed", "p.2", "Rating"],
      ]),
    ),
  );
  render(ratingsPage(made));
  const dates = within(regionNamed("Rating dates")); // G-6
  expect(dates.getByText("Example affirmation")).toBeVisible();
  expect(dates.getByRole("list", { name: /rows not placed/ })).toHaveTextContent(
    "Unplaced observation",
  );
  expect(dates.getByRole("link", { name: "Source for Unplaced observation" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-83$/),
  );
});

it("holds compound reporting units and keeps signed or exact source values separate", () => {
  const triggers = [
    ["Synthetic Agency A", "Leverage per rating_report.pdf p. 2", "5.0x", "(12.3)", "", "x", "S."],
    ["Synthetic Agency B", "FFO / debt", "12%", "15", "Minimum", "%", "S."],
  ];
  render(ratingsPage(ratings({ triggers })));
  const trigger = within(regionNamed("Rating triggers")); // G-6
  expect(trigger.getByRole("img", { name: /–12.30x against a threshold of 5.00x/ })).toBeVisible();
  expect(
    trigger.getByRole("img", { name: /FFO \/ debt: 15.0% against a threshold of 12.0%/ }),
  ).toBeVisible();
  expect(regionNamed("Rating triggers")).not.toHaveTextContent(
    // G-6
    /rating_report|%%|xx/,
  );
  fireEvent.click(trigger.getByRole("button", { name: "Table" }));
  expect(trigger.getByRole("cell", { name: "(12.3)" })).toBeVisible();
  expect(trigger.getByRole("cell", { name: "5.0x" })).toBeVisible();
});

it("leaves a trigger without an agency unplotted and keeps the written numbers in Table", () => {
  render(
    ratingsPage(
      ratings({
        triggers: [
          [
            "Not supplied: no agency was named",
            "Net leverage",
            "6.5",
            "6.1",
            "Maximum",
            "x",
            "Synthetic.",
          ],
        ],
      }),
    ),
  );
  const trigger = within(regionNamed("Rating triggers")); // G-6
  expect(trigger.getByRole("group", { name: "Agency not stated" })).toBeVisible();
  expect(trigger.queryByRole("img")).toBeNull();
  fireEvent.click(trigger.getByRole("button", { name: "Table" }));
  expect(trigger.getByRole("cell", { name: "6.5" })).toBeVisible();
  expect(trigger.getByRole("cell", { name: "6.1" })).toBeVisible();
});
