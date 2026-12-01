import {
  cleanup,
  configure,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data } from "./coverageData";

// Each test finds its first element right after render. A role query costs ~90 ms here (156 nodes,
// measured) and far more on a loaded CI runner, so the 1000 ms default let one find time out
// (run 45738808247). Still inside vitest's 5000 ms test timeout, so a real hang fails the same.
configure({ asyncUtilTimeout: 4000 });

const SHA = "b".repeat(64);
const data: Data = {
  columns: [
    { code: "CP-1", title: "Canonical data foundation" },
    { code: "CP-2", title: "Fundamental credit synthesizer" },
  ],
  issuers: [
    {
      key: "alpha",
      name: "Alpha plc",
      sector: "Aerospace",
      runs: [
        {
          key: "a1",
          folder: "alpha-run",
          asOf: "2026-03-31",
          pathway: "credit_snapshot",
          pathwayTitle: "Full credit assessment",
          cells: { "CP-1": { state: "assessed", gaps: 1 }, "CP-2": { state: "not-assessable" } },
          other: [],
        },
      ],
    },
    {
      key: "beta",
      name: "Beta SA",
      sector: "Retail",
      runs: [
        {
          key: "b1",
          folder: "beta-run",
          asOf: "2026-03-31",
          pathway: "short_snapshot",
          pathwayTitle: "Short Credit Snapshot",
          cells: { "CP-1": { state: "assessed", gaps: 0 }, "CP-2": { state: "not-in-pathway" } },
          other: [],
        },
      ],
    },
  ],
  fields: [
    {
      id: "lev",
      module: "CP-1",
      group: "Leverage",
      label: "Net debt / EBITDA",
      kind: "number",
      series: "period",
    },
    { id: "find", module: "CP-1", group: "Reader summary", label: "Finding", kind: "text" },
  ],
  facts: [
    {
      field: "lev",
      issuer: "alpha",
      run: "a1",
      period: "FY2025",
      row: null,
      text: "4.6",
      at: 4.6,
      unit: "x",
      basis: "Issuer-adjusted EBITDA.",
      line: 22,
      output: "alpha-run/CP-1.md",
      sha256: SHA,
    },
    {
      field: "lev",
      issuer: "beta",
      run: "b1",
      period: "FY2025",
      row: null,
      text: "Not supplied: cash not stated",
      at: null,
      gap: true,
      unit: "x",
      basis: "None.",
      line: 9,
      output: "beta-run/CP-1.md",
      sha256: SHA,
    },
    {
      field: "find",
      issuer: "alpha",
      run: "a1",
      period: null,
      row: null,
      text: "Covenant headroom is thin.",
      at: null,
      impact: "Waiver risk",
      confidence: "High",
      line: 12,
      output: "alpha-run/CP-1.md",
      sha256: SHA,
    },
  ],
};

function answer(body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))),
  );
}

afterEach(() => {
  // Unmount before the address is reset: this hook runs before Testing Library's own cleanup, and a
  // page still mounted writes its filters back to the address when a late update lands, so the
  // next test would start with the last one's filters (seen: sector=Chemicals, "0 of 2 issuers").
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
  window.localStorage.clear();
});

test("the matrix names each module's state in words and draws no code, hash or file name", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  const { container } = render(<Coverage />);
  const table = await screen.findByRole("table");
  const alpha = within(table).getByRole("row", { name: /Alpha plc/ });
  expect(
    within(alpha).getByLabelText(/Financial foundation.*: Delivered with gaps$/),
  ).toBeInTheDocument();
  expect(within(alpha).getByLabelText(/Fundamental credit.*: Not assessable$/)).toBeInTheDocument();
  const beta = within(table).getByRole("row", { name: /Beta SA/ });
  expect(
    within(beta).getByLabelText(/Fundamental credit.*: Not asked for in this run$/),
  ).toBeInTheDocument();
  expect(screen.getByText("2 of 2 issuers shown")).toBeInTheDocument();
  const drawn = container.textContent;
  for (const hidden of ["CP-1", "CP-2", SHA, ".md", "alpha-run", "credit_snapshot"])
    expect(drawn).not.toContain(hidden);
});

test("a rank shows the figure as written with period and basis, and missing apart", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(<Coverage />);
  const list = await screen.findByRole("list", { name: /Net debt \/ EBITDA, FY2025/ });
  const row = within(list).getByRole("listitem");
  expect(within(row).getByText("Alpha plc")).toBeInTheDocument();
  expect(within(row).getByText("4.6x")).toBeInTheDocument();
  expect(within(row).getByText(/FY2025 · Issuer-adjusted EBITDA\./)).toBeInTheDocument();
  expect(within(row).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/alpha-run#evidence/alpha-run%2FCP-1.md~${SHA}-22`,
  );
  expect(within(list).queryByText(/Beta SA/)).not.toBeInTheDocument();
  expect(
    screen.getByText("Not ranked: no figure for FY2025 in the newest run"),
  ).toBeInTheDocument();
  expect(
    within(screen.getByRole("group", { name: "Period" })).getByRole("button", { name: "FY2025" }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText(/Not supplied: cash not stated/)).toBeInTheDocument();
});

test("a bound in Rank keeps issuers with no figure listed apart, never ranked", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "4" },
  });
  const list = screen.getByRole("list", { name: /Net debt \/ EBITDA, FY2025/ });
  expect(within(list).getByText("Alpha plc")).toBeInTheDocument();
  expect(
    screen.getByText("Not ranked: no figure for FY2025 in the newest run"),
  ).toBeInTheDocument();
  expect(screen.getByText(/Not supplied: cash not stated/)).toBeInTheDocument();
  fireEvent.change(screen.getByRole("textbox", { name: /At least/ }), {
    target: { value: "5" },
  });
  expect(screen.queryByRole("list", { name: /Net debt \/ EBITDA, FY2025/ })).toBeNull();
  expect(screen.getByText(/Not supplied: cash not stated/)).toBeInTheDocument();
});

test("searching module text narrows the issuers and Find lists the passage", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=find");
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "headroom" } });
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();
  // The searched word is marked; the passage read through is exactly as written.
  const passage = screen.getByText("headroom", { selector: "mark" }).closest("p");
  expect(passage).toHaveTextContent(/^Covenant headroom is thin\.$/);
  expect(screen.getByText("Waiver risk")).toBeInTheDocument();
  expect(window.location.search).toContain("q=headroom");
});

test("ticked issuers can be saved as a group kept in this browser", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  render(<Coverage />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Compare Alpha plc" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Save ticked issuers as" }), {
    target: { value: "Watch" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save group" }));
  expect(JSON.parse(window.localStorage.getItem("credit-os-coverage-groups") ?? "")).toEqual([
    { name: "Watch", issuers: ["alpha"] },
  ]);
  fireEvent.click(
    within(screen.getByRole("group", { name: "Saved group" })).getByRole("button", {
      name: "Watch",
    }),
  );
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();
});

test("module text is drawn by the reader's rule: references stay in Evidence, codes are named", async () => {
  const [figure, gap, finding] = data.facts;
  if (!figure || !gap || !finding) throw new Error("fixture");
  answer({
    ...data,
    facts: [
      {
        ...figure,
        basis: "Carrying debt; calculated C3; annual filing pages 71 and 120.",
        heading: "Net debt / adjusted EBITDA",
      },
      gap,
      { ...finding, text: "Headroom is **thin** per CP-4.", impact: "See filing.pdf, page 12" },
    ],
  });
  window.history.replaceState(null, "", "/coverage?view=rank");
  const { container } = render(<Coverage />);
  expect(await screen.findByText(/Qualification recorded in Evidence\./)).toBeInTheDocument();
  expect(screen.getByText(/Stated as Net debt \/ adjusted EBITDA/)).toBeInTheDocument();
  expect(container.textContent).not.toContain("pages 71");
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  expect(await screen.findByText("Headroom is thin per Legal & covenants.")).toBeInTheDocument();
  expect(container.textContent).not.toContain("filing.pdf");
});

test("searching an issuer's name in Find lists that issuer's passages", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=find&q=alpha");
  render(<Coverage />);
  expect(await screen.findByText("Covenant headroom is thin.")).toBeInTheDocument();
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();
});

test("a sector in the link that no issuer has is shown as unavailable, not hidden", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?sector=Chemicals");
  render(<Coverage />);
  expect(await screen.findByRole("button", { name: "Chemicals (unavailable)" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("an unreadable bound is marked, and the detail closes when its issuer is filtered out", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  render(<Coverage />);
  fireEvent.click(await screen.findByRole("button", { name: "Alpha plc" }));
  expect(screen.getByRole("heading", { name: "Alpha plc" })).toBeInTheDocument();
  fireEvent.change(screen.getByRole("textbox", { name: /At most/ }), { target: { value: "5x" } });
  expect(screen.getByRole("textbox", { name: /At most/ })).toBeInvalid();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Sector" })).getByRole("button", { name: "Retail" }),
  );
  expect(screen.queryByRole("heading", { name: "Alpha plc" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Trend" }));
  expect(screen.queryByRole("textbox", { name: /At most/ })).not.toBeInTheDocument();
});

test("a bound filters Modules and Find as well as Rank, shows as a removable chip on each, and carries across views", async () => {
  answer(data);
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "5" },
  });
  // Alpha states 4.6x, below 5, and is removed. Beta states no figure: it was not compared, so it stays.
  expect(
    screen.getByText("1 of 2 issuers shown · 0 compared, 1 not compared (no figure for FY2025)"),
  ).toBeInTheDocument();
  const chip = screen.getByRole("button", {
    name: "Remove filter Net debt / EBITDA ≥ 5x · FY2025",
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  expect(chip).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Rank" }));
  expect(screen.getByText(/Not supplied: cash not stated/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Remove filter Net debt/ }));
  expect(screen.getByText("2 of 2 issuers shown")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Remove filter Net debt/ })).toBeNull();
});

test("a retained test preview says so, as the Library does", async () => {
  answer({ ...data, preview: { reason: "Retained preview of one run." } });
  render(<Coverage />);
  expect(await screen.findByText("Retained preview of one run.")).toBeInTheDocument();
});

test("nothing published is said plainly, with run and RV Book access", async () => {
  answer(null);
  render(<Coverage />);
  expect(await screen.findByText("No published runs yet")).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Start a run" })).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", "/start");
  expect(screen.getByRole("link", { name: "Open RV Book" })).toHaveAttribute(
    "href",
    "/coverage?view=rv-book",
  );
});

test("a fresh workspace can open the RV Book runner check before any publication", async () => {
  window.history.replaceState(null, "", "/coverage?view=rv-book");
  answer(null);
  render(<Coverage />);
  expect(await screen.findByRole("button", { name: "Check Bloomberg runner" })).toBeVisible();
  expect(screen.getByText("No RV book or market rows in this snapshot")).toBeVisible();
});

test("a read-only page with nothing published offers the Library, never a run", async () => {
  answer(null);
  render(<Coverage readOnly />);
  expect(await screen.findByRole("link", { name: "Open the Library" })).toHaveAttribute(
    "href",
    "/",
  );
  expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
});

test("with issuers listed the page draws no run action of its own: the top bar carries Start run", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  render(<Coverage />);
  await screen.findByRole("table");
  expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
});

test("an empty test preview offers the Library, never a run", async () => {
  answer({ ...data, issuers: [], preview: { reason: "Retained preview of one run." } });
  render(<Coverage />);
  expect(await screen.findByRole("link", { name: "Open the Library" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
});

test("the filter disclosure shows that it opens, and compare controls appear only once an issuer is ticked", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  render(<Coverage />);
  await screen.findByRole("table");
  const summary = screen.getByText(/^More filters/, { selector: "summary" });
  expect(summary.querySelector("svg")).toHaveClass("group-open:rotate-90");
  expect(summary.closest("details")).toHaveClass("group");
  expect(screen.queryByRole("group", { name: "Compare" })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Compare Alpha plc" }));
  const compare = screen.getByRole("group", { name: "Compare" });
  expect(compare.closest("details")).toBeNull();
  expect(within(compare).getByText("1 issuer ticked to compare")).toBeVisible();
  expect(within(compare).getByRole("textbox", { name: "Save ticked issuers as" })).toBeVisible();
});

test("an unreadable bound shows as an error chip and a marked summary with the disclosure closed", async () => {
  answer(data);
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "1,0" },
  });
  // A comma that is not a thousands group is invalid, not read as ten.
  expect(
    screen.getByRole("button", { name: "Remove filter At least: not a number" }),
  ).toBeVisible();
  expect(screen.getByText(/a bound is not a number/)).toBeVisible();
  expect(screen.getByText("2 of 2 issuers shown")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter At least: not a number" }));
  expect(screen.queryByText(/a bound is not a number/)).toBeNull();
});

function unitsData(
  units: Record<string, string | undefined>,
  values: Record<string, number>,
): Data {
  const keys = Object.keys(units);
  return {
    columns: data.columns,
    issuers: keys.map((key) => ({
      key,
      name: key.toUpperCase(),
      sector: null,
      runs: [
        {
          key: `${key}1`,
          folder: `${key}-run`,
          asOf: "2026-03-31",
          pathway: null,
          pathwayTitle: null,
          cells: {},
          other: [],
        },
      ],
    })),
    fields: [
      {
        id: "lev",
        module: "CP-1",
        group: "Leverage",
        label: "Net debt / EBITDA",
        kind: "number",
        series: "period",
      },
    ],
    facts: keys.map((key) => ({
      field: "lev",
      issuer: key,
      run: `${key}1`,
      period: "FY2025",
      row: null,
      text: String(values[key]),
      at: values[key] ?? null,
      ...(units[key] === undefined ? {} : { unit: units[key] }),
      basis: "Reported.",
      line: 1,
      output: `${key}-run/CP-1.md`,
      sha256: SHA,
    })),
  };
}

test("a bound never removes an issuer stated in another unit: it stays, listed as not compared", async () => {
  const keys = ["a", "b", "c", "d", "e", "f", "g", "h"];
  const units: Record<string, string> = Object.fromEntries(keys.map((key) => [key, "US$m"]));
  units.i = "EURm";
  const values: Record<string, number> = Object.fromEntries(keys.map((key, at) => [key, at]));
  values.i = 9;
  answer(unitsData(units, values));
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "1" },
  });
  // A is 0 (below 1) and drops; B–H pass; I is in EURm, was not compared, and stays.
  expect(
    screen.getByText("8 of 9 issuers shown · 7 compared, 1 not compared (another unit)"),
  ).toBeInTheDocument();
  expect(screen.getByText(/Not compared, stated in another unit: I \(€m\)\./)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Remove filter .*≥ \$1m · FY2025/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Rank" }));
  expect(screen.getByRole("list", { name: /reporting unit €m/ })).toBeVisible();
  expect(
    screen.getByText(/Bound not applied: this list is in €m, and the bound compares \$m\./),
  ).toBeVisible();
  // A bound below the other unit's figure does not remove it either.
  fireEvent.change(screen.getByRole("textbox", { name: /At least/ }), { target: { value: "-5" } });
  expect(screen.getByRole("list", { name: /reporting unit €m/ })).toBeVisible();
});

test("two units that tie leave the bound open and ask the reader to choose; no unit stated never wins a tie", async () => {
  answer(unitsData({ a: "x", b: "%" }, { a: 4.6, b: 610 }));
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "5" },
  });
  expect(screen.getByText("Choose a unit for the bound: % or x")).toBeVisible();
  expect(screen.getByText("2 of 2 issuers shown")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Remove filter .*≥/ })).toBeNull();
  const chips = within(screen.getByRole("group", { name: "Bound unit" }));
  expect(chips.getByRole("button", { name: "%" })).toHaveAttribute("aria-pressed", "false");
  expect(chips.getByRole("button", { name: "x" })).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(chips.getByRole("button", { name: "x" }));
  expect(screen.queryByText(/Choose a unit for the bound/)).toBeNull();
  expect(screen.getByRole("button", { name: /Remove filter .*≥ 5x · FY2025/ })).toBeVisible();
  cleanup();
  answer(unitsData({ a: "x", b: "" }, { a: 1, b: 2 }));
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "0" },
  });
  expect(screen.queryByText(/Choose a unit/)).toBeNull();
  expect(screen.getByRole("button", { name: /Remove filter .*≥ 0x · FY2025/ })).toBeVisible();
});

test("the bound chip names 'no unit stated' when that is the unit compared", async () => {
  answer(unitsData({ a: "", b: "" }, { a: 1, b: 2 }));
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "0" },
  });
  expect(
    screen.getByRole("button", { name: /Remove filter .*≥ 0 \(no unit stated\) · FY2025/ }),
  ).toBeVisible();
});

type Row = { key: string; at: number | null; unit?: string; period?: string; sector?: string };

/** One figure per row; a row with `at: null` is a stated gap. Issuers appear in first-row order. */
function figures(rows: Row[]): Data {
  const keys = [...new Set(rows.map((row) => row.key))];
  return {
    columns: data.columns,
    issuers: keys.map((key) => ({
      key,
      name: key.toUpperCase(),
      sector: rows.find((row) => row.key === key)?.sector ?? null,
      runs: [
        {
          key: `${key}1`,
          folder: `${key}-run`,
          asOf: "2026-03-31",
          pathway: null,
          pathwayTitle: null,
          cells: {},
          other: [],
        },
      ],
    })),
    fields: [
      {
        id: "lev",
        module: "CP-1",
        group: "Leverage",
        label: "Net debt / EBITDA",
        kind: "number",
        series: "period",
      },
    ],
    facts: rows.map((row, line) => ({
      field: "lev",
      issuer: row.key,
      run: `${row.key}1`,
      period: row.period ?? "FY2025",
      row: null,
      text: row.at === null ? "Not supplied: none stated" : String(row.at),
      at: row.at,
      ...(row.unit === undefined ? {} : { unit: row.unit }),
      ...(row.at === null ? { gap: true } : {}),
      basis: "Reported.",
      line,
      output: `${row.key}-run/CP-1.md`,
      sha256: SHA,
    })),
  };
}

const NINE: Row[] = [
  { key: "a", at: 6, unit: "x" },
  { key: "b", at: 7, unit: "x" },
  { key: "c", at: 8, unit: "x" },
  { key: "d", at: 9, unit: "x" },
  { key: "e", at: 10, unit: "x" },
  { key: "f", at: 2, unit: "x" },
  { key: "g", at: 40, unit: "%" },
  { key: "h", at: 3, unit: "%" },
  { key: "i", at: 5, unit: "x", period: "FY2024" },
];

async function bounded(rows: Row[], bounds: { min?: string; max?: string }, view = "rank") {
  answer(figures(rows));
  window.history.replaceState(null, "", `/coverage?view=${view}`);
  render(<Coverage />);
  for (const [side, value] of Object.entries(bounds)) {
    fireEvent.change(
      await screen.findByRole("textbox", { name: side === "min" ? /At least/ : /At most/ }),
      {
        target: { value },
      },
    );
  }
}

test("the count line counts only issuers actually compared, and names each way one was not", async () => {
  await bounded(NINE, { min: "5" });
  // 6, 7, 8, 9, 10 pass; 2 fails and goes; 40% and 3% are in another unit; I states FY2024 only.
  expect(
    screen.getByText(
      "8 of 9 issuers shown · 5 compared, 2 not compared (another unit), 1 not compared (no figure for FY2025)",
    ),
  ).toBeInTheDocument();
});

test("a lower and an upper bound count the issuers that fall between them", async () => {
  await bounded(NINE, { min: "5", max: "8" });
  expect(
    screen.getByText(
      "6 of 9 issuers shown · 3 compared, 2 not compared (another unit), 1 not compared (no figure for FY2025)",
    ),
  ).toBeInTheDocument();
});

const FIVE: Row[] = [
  { key: "a", at: 6, unit: "x" },
  { key: "b", at: 7, unit: "x" },
  { key: "c", at: 5, unit: "x" },
  { key: "c", at: 9, unit: "x" },
  { key: "d", at: null, unit: "x" },
  { key: "e", at: 1, unit: "x" },
];

test("an issuer that states a period twice, or states a gap, stays under a bound with its own reason", async () => {
  await bounded(FIVE, { min: "5" }, "matrix");
  expect(
    screen.getByText("4 of 5 issuers shown · 2 compared, 2 not compared (no figure for FY2025)"),
  ).toBeInTheDocument();
  expect(
    screen.getByText(
      "Not compared, no figure for FY2025: C (states it more than once); D (states a gap).",
    ),
  ).toBeInTheDocument();
  // Modules and Find keep them as rows and passages, not only Rank.
  expect(screen.getByRole("button", { name: "C" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "D" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "E" })).toBeNull();
});

test("a bound typed where no issuer states a figure still shows its chip and keeps every issuer", async () => {
  await bounded(
    [
      { key: "a", at: null, unit: "x" },
      { key: "b", at: null, unit: "x" },
    ],
    { min: "1" },
    "matrix",
  );
  expect(
    screen.getByRole("button", { name: "Remove filter Net debt / EBITDA ≥ 1 · FY2025" }),
  ).toBeVisible();
  expect(
    screen.getByText("2 of 2 issuers shown · 0 compared, 2 not compared (no figure for FY2025)"),
  ).toBeInTheDocument();
  expect(
    screen.getByText("Not compared, no figure for FY2025: A (states a gap); B (states a gap)."),
  ).toBeInTheDocument();
});

test("a unit chosen for one period or figure is forgotten when the period changes", async () => {
  answer(
    figures([
      { key: "a", at: 4, unit: "x" },
      { key: "b", at: 400, unit: "%" },
      { key: "a", at: 5, unit: "x", period: "FY2024" },
      { key: "b", at: 500, unit: "%", period: "FY2024" },
    ]),
  );
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "1" },
  });
  expect(screen.getByText("Choose a unit for the bound: % or x")).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Bound unit" })).getByRole("button", { name: "x" }),
  );
  expect(screen.queryByText(/Choose a unit/)).toBeNull();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Period" })).getByRole("button", { name: "FY2024" }),
  );
  expect(screen.getByText("Choose a unit for the bound: % or x")).toBeVisible();
});

test("the bound's unit is read from the issuers the other filters keep", async () => {
  answer(
    figures([
      { key: "a", at: 4, unit: "x", sector: "Retail" },
      { key: "b", at: 400, unit: "%", sector: "Mining" },
    ]),
  );
  render(<Coverage />);
  fireEvent.change(await screen.findByRole("textbox", { name: /At least/ }), {
    target: { value: "1" },
  });
  expect(screen.getByText("Choose a unit for the bound: % or x")).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Sector" })).getByRole("button", { name: "Retail" }),
  );
  expect(screen.queryByText(/Choose a unit/)).toBeNull();
  expect(screen.getByRole("button", { name: /Remove filter .*≥ 1x · FY2025/ })).toBeVisible();
});

test("periods no rule can order open on the first stated and say so", async () => {
  answer(
    figures([
      { key: "a", at: 4, unit: "x", period: "Second half" },
      { key: "a", at: 4.5, unit: "x", period: "First half" },
    ]),
  );
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(<Coverage />);
  expect(
    within(await screen.findByRole("group", { name: "Period" })).getByRole("button", {
      name: "Second half",
    }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(
    screen.getByText(
      "Periods are in the order the modules state them; this page could not put them in time order.",
    ),
  ).toBeVisible();
});

test("the module, confidence, pathway, order, grouping and clear controls act on the page", async () => {
  const [figure, gap, finding] = data.facts;
  if (!figure || !gap || !finding) throw new Error("fixture");
  answer({
    ...data,
    fields: [
      ...data.fields,
      { id: "conf", module: "CP-1", group: "Reader summary", label: "Confidence", kind: "choice" },
    ],
    facts: [
      figure,
      gap,
      finding,
      { ...finding, field: "conf", text: "High", impact: undefined, confidence: undefined },
    ],
  });
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(<Coverage />);
  await screen.findByRole("list", { name: /Net debt \/ EBITDA, FY2025/ });
  const order = screen.getByRole("group", { name: "Order" });
  const pressed = (name: string) =>
    within(order).getByRole("button", { name }).getAttribute("aria-pressed");
  expect(pressed("Highest first")).toBe("true");
  fireEvent.click(within(order).getByRole("button", { name: "Lowest first" }));
  expect(pressed("Lowest first")).toBe("true");
  fireEvent.change(screen.getByRole("combobox", { name: "Group by" }), {
    target: { value: "sector" },
  });
  expect(screen.getByRole("combobox", { name: "Group by" })).toHaveValue("sector");

  expect(screen.queryByRole("combobox", { name: "Module state" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("combobox", { name: "Module" }), { target: { value: "CP-2" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Module state" }), {
    target: { value: "not-assessable" },
  });
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();

  fireEvent.change(screen.getByRole("combobox", { name: "Module" }), { target: { value: "all" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Module confidence" }), {
    target: { value: "conf" },
  });
  expect(screen.getByRole("combobox", { name: "Is" })).toHaveValue("all");
  fireEvent.change(screen.getByRole("combobox", { name: "Is" }), { target: { value: "High" } });
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByText("2 of 2 issuers shown")).toBeInTheDocument();
});

test("the trend view draws the figure by period, and only ticked issuers can be kept", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=trend");
  render(<Coverage />);
  expect(
    await screen.findByRole("region", { name: "Net debt / EBITDA by period, table" }),
  ).toBeInTheDocument();
  // The address is written by a passive effect, which can land after the table is found.
  await waitFor(() => {
    expect(window.location.search).toContain("field=lev");
  });
  fireEvent.click(
    within(screen.getByRole("group", { name: "View" })).getByRole("button", { name: "Modules" }),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "Compare Beta SA" }));
  expect(screen.getByText("1 issuer ticked to compare")).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show only ticked issuers" }));
  expect(screen.getByText("1 of 2 issuers shown")).toBeInTheDocument();
  expect(window.location.search).toContain("view=matrix");
});

test("a module code in a figure's label or stated heading is drawn as the module's name", async () => {
  const [figure, ...rest] = data.facts;
  const [lev, ...others] = data.fields;
  if (!figure || !lev) throw new Error("fixture");
  answer({
    ...data,
    fields: [{ ...lev, group: "CP-1 leverage", label: "Net debt / EBITDA per CP-2" }, ...others],
    facts: [{ ...figure, heading: "As CP-1 states it" }, ...rest],
  });
  window.history.replaceState(null, "", "/coverage?view=rank");
  const { container } = render(<Coverage />);
  expect(
    await screen.findByRole("heading", {
      name: "Net debt / EBITDA per Fundamental credit, FY2025, ranked",
    }),
  ).toBeVisible();
  expect(screen.getByText(/Stated as As Financial foundation states it/)).toBeVisible();
  expect(container.innerHTML).not.toMatch(/>[^<]*CP-\d|aria-label="[^"]*CP-\d|title="[^"]*CP-\d/);
});

test("Coverage opens Monitor by default and keeps named analytics regions honest", async () => {
  window.history.replaceState(null, "", "/coverage");
  answer(data);
  render(<Coverage />);
  const monitor = await screen.findByRole("table", { name: "Monitor" });
  expect(
    within(within(monitor).getByRole("row", { name: /Alpha plc/ })).getByRole("link", {
      name: "Open run",
    }),
  ).toHaveAttribute("href", "/report/alpha-run");
  expect(
    within(within(monitor).getByRole("row", { name: /Beta SA/ })).getByRole("link", {
      name: "Open run",
    }),
  ).toHaveAttribute("href", "/report/beta-run");
  expect(
    screen.getByRole("region", { name: "Issuers left out of one or more measures" }),
  ).toHaveTextContent("Alpha plc: Total debt / EBITDA: no figure");
  expect(screen.getByRole("heading", { name: "Monitor" })).toBeInTheDocument();
  expect(
    screen.getByText(
      /Every figure and sentence is as its module wrote it, except those marked computed/,
    ),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("row", { name: /Beta SA/ }));
  fireEvent.click(screen.getByRole("button", { name: "Refinancing" }));
  expect(await screen.findByRole("table", { name: "Maturity wall totals" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Refinancing" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Market" }));
  expect(await screen.findByRole("table", { name: "Market observations" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Market" })).toHaveTextContent(
    "This page could not read yields and maturities for 2 issuers.",
  );
  expect(screen.getByRole("button", { name: "Beta SA" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Headroom" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Headroom" }));
  expect(screen.getByRole("region", { name: "Headroom" })).toHaveTextContent(
    "This page could not read base and downside cases.",
  );
});

test("Coverage renders the Patterns analytics when its tab is selected", async () => {
  window.history.replaceState(null, "", "/coverage?view=patterns");
  answer(data);
  render(<Coverage />);
  expect(
    await screen.findByRole("table", { name: "Level versus difference data" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Patterns" })).toBeInTheDocument();
});

test("Modules and Rank deep links continue to select their existing views", async () => {
  answer(data);
  window.history.replaceState(null, "", "/coverage?view=matrix");
  render(<Coverage />);
  expect(await screen.findByRole("table")).toBeInTheDocument();
  cleanup();
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(<Coverage />);
  expect(await screen.findByRole("list", { name: /Net debt/ })).toBeInTheDocument();
});
