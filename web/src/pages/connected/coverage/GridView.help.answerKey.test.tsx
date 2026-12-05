// S6-B0 key B1h-1 (S6-Q11, S6-Q27): the grid's column help is the column heading's own tooltip and
// accessible description; the "Key" list is gone. Written by hand; the implementer does not edit it.
// How L-S2b draws `help` (web/src/components/application/table/table.tsx:106-140): the `th` itself is
// the tooltip trigger (`<Tooltip><AriaFocusable><th aria-describedby={helpId}>`, :112-118) and
// `help` is a `hidden` span the heading points at (:133-137); no control is added, the name stays the
// label. data-table.tsx:239 passes `column.help` through. S2's own tests are
// data-table.help.answerKey.test.tsx:39-73 (description, no inner control, hover) and
// data-table.helpFocus.test.tsx:7-21 (keyboard focus); this key drives the tooltip the same way.
// Note for the implementer: a heading with help holds a hidden span, so `th.textContent` includes the
// help words; R16/K1's `headings()` (GridView.answerKey.test.tsx, textContent) is not a name reader here.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Coverage } from "../Coverage";
import type { Coverage as Data } from "../coverageData";
import { GridView } from "./GridView";
import { allColumns, groupOf, LIQUIDITY, rowsOf, type Column, type Reply } from "./model";
import { build, CASH, fact, NET, UNDRAWN } from "./replyFixture";

// replyFixture.ts:5 (not exported)
const COVER = "cp-1/coverage-data/interest-cover";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

// spec 6.5 never-drawn words (plan standing lines) and G-3's warm / hot.
const NEVER_DRAWN =
  /\b(warm|hot|score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/iu;

// The median sentence: columnHelp.ts:3.
const MEDIAN = "△ above · ▽ below · ○ at the group median (computed; three or more).";

// Headings with help: [column id, accessible name, exact help string].
// Names: model.ts:373-379 (labels), :409-413 (columnLabel: "Net lev", "Int cover", "Δ Net lev YoY").
// Strings: columnHelp.ts:16-17 (delta), :18 (rating), :19-21 (DM), :22 (Liquidity),
// :24-27 (banded field: `A dot marks <warm> (amber) or <hot> (red). ` + MEDIAN); bounds are the
// fixture's bands, leverage [5.5, 7] and cover [2.5, 2] (replyFixture.ts:79), written as
// model.ts:481-492 words them.
const HELPED: readonly { id: string; name: string; help: string }[] = [
  {
    id: `fact:${NET}`,
    name: "Net lev",
    help: `A dot marks 5.5x–7.0x (amber) or 7.0x and above (red). ${MEDIAN}`,
  },
  {
    id: `fact:${COVER}`,
    name: "Int cover",
    help: `A dot marks 2.0x–2.5x (amber) or below 2.0x (red). ${MEDIAN}`,
  },
  {
    id: `delta:${NET}`,
    name: "Δ Net lev YoY",
    help: "The change from a year earlier, computed. Green better, red worse; grey for a measure the badge colours do not cover, a leverage at or below zero, or a negative cover. Money shows growth, others the difference.",
  },
  {
    id: "rating",
    name: "Composite rating",
    help: "c = computed: the composite of the agency ratings.",
  },
  {
    id: "mkt:dm",
    name: "3Y DM",
    help: "Marks count instruments of the same seniority, tenor, rating bucket and currency.",
  },
  {
    id: LIQUIDITY,
    name: "Liquidity (cash + undrawn)",
    help: `${MEDIAN} c = computed: cash + undrawn committed facilities.`,
  },
];

// Headings whose columnHelp is null (columnHelp.ts:25 and the fall-through; plan 3.6 last bullet).
// Names: model.ts:373-378 and :404.
const BARE: readonly { id: string; name: string }[] = [
  { id: "issuer", name: "Issuer" },
  // §3.5: the run's own sector column is headed "Run sector" (S6-C6-K)
  { id: "sector", name: "Run sector" },
  { id: "agency:moodys", name: "Moody's" },
  { id: "agency:sp", name: "S&P" },
  { id: "agency:fitch", name: "Fitch" },
  { id: "news", name: "News" },
];

const data = (): Reply =>
  build(
    ["a", "b"],
    [
      fact("a", NET, "6.53", "x"),
      fact("a", NET, "5.00", "x", "FY2023", null),
      fact("a", COVER, "2.00", "x"),
      fact("a", CASH, "300", "US$m"),
      fact("a", UNDRAWN, "450", "US$m"),
      fact("b", NET, "4.00", "x"),
    ],
  );

function draw(reply: Reply) {
  const group = groupOf(reply.periodGroups, null);
  if (!group) throw new Error("the fixture holds no period group");
  const catalogue = allColumns(reply);
  const columns = [...HELPED, ...BARE].map(({ id }): Column => {
    const found = catalogue.find((column) => column.id === id);
    if (!found) throw new Error(`no column ${id}`);
    return found;
  });
  return render(
    <GridView
      data={reply}
      rows={rowsOf(reply, group)}
      columns={columns}
      sort={null}
      onSort={vi.fn()}
      selected={null}
      onSelect={vi.fn()}
    />,
  );
}

const heading = (name: string) => screen.getByRole("columnheader", { name });

describe("B1h-1: header help on the grid", () => {
  it("1. every column with columnHelp carries exactly that string as its accessible description", () => {
    draw(data());
    for (const { name, help } of HELPED) {
      expect(heading(name), name).toHaveAccessibleDescription(`sortable column ${help}`);
    }
  });

  it("2. a heading whose columnHelp is null has no help description", () => {
    draw(data());
    for (const { name } of BARE) {
      const head = heading(name);
      // react-aria describes every sortable heading as "sortable column" (aria-describedby on the th);
      // all Coverage headings sort, so a heading with no help reads that and nothing else.
      expect(head, name).toHaveAccessibleDescription(/^(|sortable column)$/u);
      for (const { help } of HELPED) expect(head, name).not.toHaveAccessibleDescription(help);
    }
  });

  it("3. every heading keeps its name and holds no focusable control of its own", () => {
    draw(data());
    const named = screen.getAllByRole("columnheader");
    expect(named).toHaveLength(HELPED.length + BARE.length);
    for (const { name } of [...HELPED, ...BARE]) {
      const head = heading(name); // found by its exact accessible name
      expect(within(head).queryAllByRole("button"), name).toHaveLength(0);
      // As data-table.help.answerKey.test.tsx:39-47: nothing nested is a tab stop or a link.
      const inner = [...head.querySelectorAll("button, a[href], input, [tabindex]")].filter(
        (el) => el !== head,
      );
      expect(inner, name).toHaveLength(0);
    }
  });

  it("4a. keyboard focus on a heading with help shows a tooltip with that text", async () => {
    // data-table.helpFocus.test.tsx:7-21 drives it the same way (react-aria shows it in jsdom).
    draw(data());
    for (const { name, help } of HELPED) {
      const head = heading(name);
      await act(async () => {
        head.focus();
        await Promise.resolve();
      });
      expect(await screen.findByRole("tooltip"), name).toHaveTextContent(help);
      await act(async () => {
        head.blur();
        await Promise.resolve();
      });
      await waitFor(() => {
        expect(screen.queryByRole("tooltip")).toBeNull();
      });
    }
  });

  it("4b. hovering a heading with help shows a tooltip with that text", async () => {
    // data-table.help.answerKey.test.tsx:49-63: the pointer events a browser sends.
    draw(data());
    for (const { name, help } of HELPED) {
      const head = heading(name);
      await act(async () => {
        fireEvent.pointerMove(head, { pointerType: "mouse" });
        fireEvent.pointerEnter(head, { pointerType: "mouse" });
        fireEvent.mouseEnter(head);
        fireEvent.mouseMove(head);
        await Promise.resolve();
      });
      expect(await screen.findByRole("tooltip"), name).toHaveTextContent(help);
      await act(async () => {
        fireEvent.pointerLeave(head, { pointerType: "mouse" });
        fireEvent.mouseLeave(head);
        head.blur();
        await Promise.resolve();
      });
      await waitFor(() => {
        expect(screen.queryByRole("tooltip")).toBeNull();
      });
    }
  });

  it("6. no heading's description holds warm, hot or a never-drawn word", () => {
    draw(data());
    for (const head of screen.getAllByRole("columnheader")) {
      const ids = (head.getAttribute("aria-describedby") ?? "").split(" ").filter(Boolean);
      const description = ids.map((id) => document.getElementById(id)?.textContent ?? "").join(" ");
      expect(description).not.toMatch(NEVER_DRAWN);
    }
    // The grid at rest, headings included (their hidden help spans are text), holds no such word.
    expect(screen.getByRole("region", { name: "Coverage grid" }).textContent).not.toMatch(
      NEVER_DRAWN,
    );
  });
});

describe("B1h-1: the page draws no Key list", () => {
  function serve(body: Data) {
    vi.stubGlobal(
      "fetch",
      vi.fn((address: string) =>
        Promise.resolve(
          address.includes("/connected/screens")
            ? new Response("{}", { status: 404 })
            : new Response(JSON.stringify(body), { status: 200 }),
        ),
      ),
    );
  }

  it("5. the whole Coverage page has no list named Key, and its grid headings carry the help", async () => {
    serve(data());
    render(<Coverage />);
    const region = await screen.findByRole("region", { name: "Coverage grid" });
    await within(region).findByRole("link", { name: "Issuer A" });
    // G-24 / S6-Q11: Coverage.tsx:424-431 draws `<ul aria-label="Key">` until B1h removes it.
    expect(screen.queryByRole("list", { name: "Key" })).toBeNull();
    // The page's grid passes the help (GridView.tsx:255-262 builds the columns without it today).
    const net = within(region).getByRole("columnheader", { name: "Net lev" });
    expect(net).toHaveAccessibleDescription(`sortable column ${HELPED[0]?.help ?? ""}`);
  });
});
