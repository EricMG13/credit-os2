// The feed controls: freshness line, Top or Latest, kind tabs, search, new stories, Show older.
// Expected headlines and wording come from the mock and predecessor documents and the fixture's id
// lists (main For you: top corvane, tessaly, halvorsen, brightwell; latest corvane, tessaly,
// brightwell, halvorsen; waiting oakhaven, pellant, brightwell-clearance, oakhaven-affirm; older
// lenmark, karsten).
import { fireEvent, render, screen, within } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { FeedControls } from "./FeedControls";
import { RunChangesRail } from "./RunChangesRail";
import { show } from "./test-helpers";

/** A copy of the fixture slice with scene `id`'s freshness replaced. */
function withFreshness(id: string, freshness: Record<string, unknown>): unknown {
  const copy = structuredClone(fixture.slice);
  const scene = copy.scenes.find((s) => s.id === id);
  if (scene === undefined) throw new Error("the fixture holds the scene");
  Object.assign(scene.snapshot.feed.freshness, freshness);
  return copy;
}

/** The reader scene with its one source made Failing, as the slice ties it to the feed's failing text, and `freshness` replaced. */
function withFailingSource(freshness: Record<string, unknown>): unknown {
  const copy = structuredClone(fixture.slice);
  const scene = copy.scenes.find((s) => s.id === "reader");
  const source = scene?.snapshot.settings.sources[0];
  if (scene === undefined || source === undefined) throw new Error("the fixture holds the scene");
  Object.assign(source, { health: "Failing", reason: "No reply from the source" });
  Object.assign(scene.snapshot.feed.freshness, { failing: "1 source failing", ...freshness });
  return copy;
}

const CORVANE = "Corvane Packaging to close two plants as volumes fall";
const TESSALY = "Competition authority opens in-depth review of Tessaly Telecom's tower sale";
const HALVORSEN = "Northgate Ratings downgrades Halvorsen Marine to B+";
const BRIGHTWELL = "Brightwell Foods extends its term loan by three years";
const OAKHAVEN = "Notice of initial review: Oakhaven Lines and Pellant Terminals";
const PELLANT = "Pellant Terminals plans first bond issue";
const CLEARANCE = "Authority clears Brightwell Foods' dairy purchase with conditions";
const AFFIRM = "Northgate Ratings affirms Oakhaven Lines at BB, outlook to positive";
const LENMARK = "Lenmark Retail secures a covenant waiver from its banks";
const KARSTEN = "Karsten Power files its annual report with the securities regulator";
const WEEKLY = "Leveraged credit: the week to 13 November";

/** The headlines drawn, in order. */
const headlines = () =>
  screen
    .getAllByRole("article")
    .map((a) => within(a).getByRole("heading", { level: 2 }).textContent);
const noArticles = () => expect(screen.queryByRole("article")).not.toBeInTheDocument();
const tab = (name: string) => screen.getByRole("tab", { name });
const search = () => screen.getByRole("textbox", { name: "Search stories" });
const type = (value: string) => fireEvent.change(search(), { target: { value } });

describe("Signal selection indicators", () => {
  const pressedFilterClasses = [
    "border-pastel-blue-ink",
    "bg-surface-selected",
    "text-text-primary",
    "inset-ring-1",
    "inset-ring-pastel-blue-ink",
    "forced-colors:border-dashed",
  ];

  it("moves the persistent market filter indicator with the pressed market", () => {
    show("/signal/main/feed/for-you");
    const group = within(screen.getByRole("group", { name: "Market filter" }));
    const all = group.getByRole("button", { name: "All markets", pressed: true });
    const clos = group.getByRole("button", { name: "CLOs", pressed: false });
    expect.soft(all).toHaveClass(...pressedFilterClasses);
    expect.soft(all).not.toHaveClass("border-border-control");
    expect(clos).toHaveClass("border-border-control", "bg-surface-card", "text-text-small-strong");
    expect(clos).not.toHaveClass("border-pastel-blue-ink");
    expect(clos).not.toHaveClass("inset-ring-pastel-blue-ink");
    fireEvent.click(clos);
    expect(clos).toHaveAttribute("aria-pressed", "true");
    expect.soft(clos).toHaveClass(...pressedFilterClasses);
    expect.soft(clos).not.toHaveClass("border-border-control");
    expect(all).toHaveAttribute("aria-pressed", "false");
    expect(all).toHaveClass("border-border-control");
    expect.soft(all).not.toHaveClass("border-pastel-blue-ink");
  });

  it("gives the selected story order a thicker border in every color mode", () => {
    show("/signal/main/feed/for-you");
    const order = within(screen.getByRole("radiogroup", { name: "Order of stories" }));
    const top = order.getByRole("radio", { name: "Top" });
    const latest = order.getByRole("radio", { name: "Latest" });
    for (const radio of [top, latest]) {
      expect
        .soft(radio)
        .toHaveClass(
          "selected:z-1",
          "selected:bg-surface-selected",
          "selected:text-text-primary",
          "selected:before:border-2",
          "not-forced-colors:selected:before:border-pastel-blue-ink",
          "forced-colors:selected:before:border-[Highlight]",
          "forced-colors:selected:before:[forced-color-adjust:none]",
        );
      expect.soft(radio).not.toHaveClass("selected:bg-primary_hover");
    }
    expect(top).toHaveAttribute("data-selected", "true");
    fireEvent.click(latest);
    expect(top).not.toHaveAttribute("data-selected");
    expect(latest).toHaveAttribute("data-selected", "true");
  });

  it("uses the selected story kind's brand text and moves the motion marker", () => {
    show("/signal/main/feed/for-you");
    const all = screen.getByRole("tab", { name: "All", selected: true });
    const news = screen.getByRole("tab", { name: "News", selected: false });
    expect.soft(all).toHaveClass("text-brand-secondary");
    expect.soft(all).not.toHaveClass("text-text-small-strong");
    expect(all.querySelector("[data-motion]")).not.toBeNull();
    expect(news).toHaveClass("text-text-small-strong");
    expect(news).not.toHaveClass("text-brand-secondary");
    fireEvent.click(news);
    expect(news).toHaveAttribute("aria-selected", "true");
    expect.soft(news).toHaveClass("text-brand-secondary");
    expect.soft(news).not.toHaveClass("text-text-small-strong");
    expect(news.querySelector("[data-motion]")).not.toBeNull();
    expect(all).toHaveClass("text-text-small-strong");
    expect(all).not.toHaveClass("text-brand-secondary");
  });

  it("marks pressed reading controls and moves the leading edge with the selected story", () => {
    show("/signal/main/feed/for-you");
    const split = screen.getByRole("button", { name: "Split pane", pressed: false });
    expect(split).toHaveClass("border-border-control");
    expect(split).not.toHaveClass(
      "border-pastel-blue-ink",
      "inset-ring-1",
      "inset-ring-pastel-blue-ink",
    );
    fireEvent.click(split);
    expect(split).toHaveAttribute("aria-pressed", "true");
    expect.soft(split).toHaveClass(...pressedFilterClasses);
    expect.soft(split).not.toHaveClass("border-border-control");

    const previews = screen.getByRole("button", { name: "Show article previews", pressed: false });
    expect(previews).toHaveClass("border-border-control");
    expect(previews).not.toHaveClass(
      "border-pastel-blue-ink",
      "inset-ring-1",
      "inset-ring-pastel-blue-ink",
    );
    fireEvent.click(previews);
    expect(previews).toHaveAttribute("aria-pressed", "true");
    expect.soft(previews).toHaveClass(...pressedFilterClasses);
    expect.soft(previews).not.toHaveClass("border-border-control");

    const list = within(screen.getByRole("region", { name: "Updates list" }));
    const first = list.getByRole("button", { name: new RegExp(CORVANE), pressed: true });
    const next = list.getByRole("button", { name: new RegExp(TESSALY), pressed: false });
    expect.soft(first).toHaveClass("bg-surface-selected", "border-s-2", "border-s-pastel-blue-ink");
    expect(next).not.toHaveClass("border-s-pastel-blue-ink");
    fireEvent.click(next);
    expect(first).toHaveAttribute("aria-pressed", "false");
    expect(first).not.toHaveClass("border-s-pastel-blue-ink");
    expect(next).toHaveAttribute("aria-pressed", "true");
    expect(next).toHaveClass("bg-surface-selected", "border-s-pastel-blue-ink");
  });

  it("shows a persistent indicator on the pressed covenant quick filter", () => {
    render(
      <RunChangesRail
        items={[]}
        filters={[{ id: "tight_headroom", label: "Tight headroom", issuerKeys: ["halvorsen"] }]}
        selected="tight_headroom"
        onSelect={vi.fn()}
      />,
    );

    const tight = screen.getByRole("button", { name: "Tight headroom", pressed: true });
    expect.soft(tight).toHaveClass(...pressedFilterClasses);
    expect.soft(tight).not.toHaveClass("border-border-control");
    const all = screen.getByRole("button", { name: "All issuers", pressed: false });
    expect(all).toHaveClass("border-border-control");
    expect(all).not.toHaveClass(
      "border-pastel-blue-ink",
      "inset-ring-1",
      "inset-ring-pastel-blue-ink",
    );
  });

  it("gives the enabled time window a control border and strong labels while moving its marker", () => {
    show("/signal/main/feed/for-you");
    const track = screen.getByRole("group", { name: "Time window" });
    const current = within(track).getByRole("button", { name: "All", pressed: true });
    const next = within(track).getByRole("button", { name: "1Y", pressed: false });
    expect(next).toBeEnabled();
    expect.soft(track).toHaveClass("border-border-control");
    expect.soft(track).not.toHaveClass("border-border-hairline");
    expect.soft(track).toHaveClass("[&>button[aria-pressed=false]]:text-text-small-strong");
    expect(current.querySelector("[data-motion]")).not.toBeNull();
    fireEvent.click(next);
    expect(next).toHaveAttribute("aria-pressed", "true");
    expect(next.querySelector("[data-motion]")).not.toBeNull();
  });

  it("aligns both collapsed active filter clears with the 36px toolbar controls", () => {
    const onWindowFilter = vi.fn();
    const onMarketFilter = vi.fn();
    render(
      <FeedControls
        kind="all"
        onKind={vi.fn()}
        query=""
        onQuery={vi.fn()}
        windowFilter="1Y"
        onWindowFilter={onWindowFilter}
        marketFilter="CLOs"
        onMarketFilter={onMarketFilter}
        collapseEmptyFilters
        above={null}
      >
        <p>Stories</p>
      </FeedControls>,
    );

    const window = screen.getByRole("button", { name: "1Y ×", pressed: true });
    const market = screen.getByRole("button", { name: "CLOs ×", pressed: true });
    expect.soft(window).toHaveClass("min-h-9");
    expect.soft(market).toHaveClass("min-h-9");
    for (const filter of [window, market]) {
      expect.soft(filter).toHaveClass(...pressedFilterClasses);
      expect.soft(filter).not.toHaveClass("border-border-control");
    }
    const showFilters = screen.getByRole("button", { name: "Show empty filters" });
    expect(showFilters).toHaveClass("border-border-control");
    expect(showFilters).not.toHaveClass("border-pastel-blue-ink");
    fireEvent.click(window);
    fireEvent.click(market);
    expect(onWindowFilter).toHaveBeenCalledWith(null);
    expect(onMarketFilter).toHaveBeenCalledWith(null);
  });
});

describe("the freshness line", () => {
  it("says Sources checked with the delivered time, with a filled circle", () => {
    const { container } = show("/signal/reader/feed/for-you");
    expect(screen.getByText("Sources checked 6 min ago")).toBeInTheDocument();
    expect(container.querySelector("[data-shape='filled circle']")).not.toBeNull();
  });

  it("says main's failing source in the line, with a triangle", () => {
    const { container } = show("/signal/main/feed/for-you");
    expect(screen.getByText("Sources checked 6 min ago · 1 source failing")).toBeInTheDocument();
    expect(container.querySelector("[data-shape='triangle']")).not.toBeNull();
  });

  it("keeps freshness beside the title and puts order with the story search", () => {
    show("/signal/main/feed/for-you");
    const title = screen.getByRole("heading", { level: 1, name: "For you" });
    const row = title.parentElement;
    expect(row?.textContent).toBe("For youSources checked 6 min ago · 1 source failing");
    const order = screen.getByRole("radiogroup", { name: "Order of stories" });
    expect(order.parentElement).toContainElement(search());
  });

  it("says Checking sources with a ring while the first check runs", () => {
    const { container } = show("/signal/no-name/feed/for-you");
    expect(screen.getByText("Checking sources")).toBeInTheDocument();
    expect(container.querySelector("[data-shape='ring']")).not.toBeNull();
    expect(container.querySelector("[class*='animate']")).toBeNull();
  });

  it("says Sources not checked yet with a ring", () => {
    const { container } = show("/signal/not-checked/feed/for-you");
    expect(screen.getByText("Sources not checked yet")).toBeInTheDocument();
    expect(container.querySelector("[data-shape='ring']")).not.toBeNull();
  });

  it("says Source status unavailable with a warning triangle", () => {
    const { container } = show(
      "/signal/main/feed/for-you",
      withFreshness("main", { state: "unavailable", checked: null }),
    );
    expect(screen.getByText("Source status unavailable · 1 source failing")).toBeInTheDocument();
    expect(container.querySelector("[data-shape='triangle']")).not.toBeNull();
  });

  it("appends the delivered failing text and the delivered error text, with a triangle", () => {
    const { container } = show(
      "/signal/main/feed/for-you",
      withFreshness("main", {
        failing: "2 sources failing",
        error: "the check reported an error",
      }),
    );
    expect(
      screen.getByText(
        "Sources checked 6 min ago · 2 sources failing · the check reported an error",
      ),
    ).toBeInTheDocument();
    expect(container.querySelector("[data-shape='triangle']")).not.toBeNull();
  });

  it("appends only the failing text when there is no error text", () => {
    show("/signal/reader/feed/for-you", withFailingSource({}));
    expect(screen.getByText("Sources checked 6 min ago · 1 source failing")).toBeInTheDocument();
  });

  it("says Source status unavailable alone when nothing is failing and no error is delivered", () => {
    show(
      "/signal/reader/feed/for-you",
      withFreshness("reader", { state: "unavailable", checked: null }),
    );
    expect(screen.getByText("Source status unavailable")).toBeInTheDocument();
  });

  it("keeps the delivered failing suffix when sources are not checked yet", () => {
    show(
      "/signal/main/feed/for-you",
      withFreshness("main", { state: "not-checked", checked: null, failing: "2 sources failing" }),
    );
    expect(screen.getByText("Sources not checked yet · 2 sources failing")).toBeInTheDocument();
  });

  it.each(["not-checked", "checking", "unavailable"])(
    "draws the warning triangle for the %s state when an error text is delivered",
    (state) => {
      const { container } = show(
        "/signal/main/feed/for-you",
        withFreshness("main", { state, checked: null, error: "the check reported an error" }),
      );
      expect(container.querySelector("[data-shape='triangle']")).not.toBeNull();
      expect(screen.getByText(/ · the check reported an error$/)).toBeInTheDocument();
    },
  );

  it("draws the page title at the design's h1 size, as the shell's page header does", () => {
    show("/signal/main/feed/for-you");
    const title = screen.getByRole("heading", { level: 1 });
    expect(title.className.split(" ")).toEqual(
      expect.arrayContaining(["font-display", "text-h1", "wrap-anywhere"]),
    );
    expect(title.className).not.toContain("text-h2");
  });
});

describe("Top or Latest", () => {
  it("starts on Top for For you, and Latest reorders by the view's latest ids", () => {
    show("/signal/main/feed/for-you");
    const group = screen.getByRole("radiogroup", { name: "Order of stories" });
    const top = within(group).getByRole("radio", { name: "Top" });
    const latest = within(group).getByRole("radio", { name: "Latest" });
    expect(top).toBeChecked();
    expect(headlines()).toEqual([CORVANE, TESSALY, HALVORSEN, BRIGHTWELL]);
    fireEvent.click(latest);
    expect(latest).toBeChecked();
    expect(headlines()).toEqual([CORVANE, TESSALY, BRIGHTWELL, HALVORSEN]);
    fireEvent.click(top);
    expect(headlines()).toEqual([CORVANE, TESSALY, HALVORSEN, BRIGHTWELL]);
  });

  it.each([
    ["main Latest", "/signal/main/feed/latest", [OAKHAVEN, PELLANT]],
    ["main Saved", "/signal/main/feed/saved", [HALVORSEN, CLEARANCE]],
    ["reader Latest", "/signal/reader/feed/latest", [CORVANE, BRIGHTWELL]],
  ])("draws no switch on %s, only its latest order", (_name, hash, expected) => {
    show(hash);
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /Top|Latest/ })).not.toBeInTheDocument();
    expect(headlines()).toEqual(expected);
  });

  it("draws the switch on a topic view, on Top", () => {
    show("/signal/main/topic/shipping");
    expect(screen.getByRole("radio", { name: "Top" })).toBeChecked();
  });

  it("is reachable and operable from the keyboard", () => {
    show("/signal/main/feed/for-you");
    const top = screen.getByRole("radio", { name: "Top" });
    top.focus();
    fireEvent.keyDown(top, { key: "ArrowRight" });
    const latest = screen.getByRole("radio", { name: "Latest" });
    expect(latest).toHaveFocus();
    fireEvent.keyDown(latest, { key: " " });
    fireEvent.keyUp(latest, { key: " " });
    expect(latest).toBeChecked();
    expect(headlines()).toEqual([CORVANE, TESSALY, BRIGHTWELL, HALVORSEN]);
  });

  it("starts each view afresh: moving to another view resets the order, kind and search", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(screen.getByRole("radio", { name: "Latest" }));
    fireEvent.click(tab("News"));
    type("Corvane");
    window.location.hash = "#/signal/main/topic/shipping";
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByRole("radio", { name: "Top" })).toBeChecked();
    expect(tab("All")).toHaveAttribute("aria-selected", "true");
    expect(search()).toHaveValue("");
  });
});

describe("the kind tabs", () => {
  it("offers All, Regulatory cases, News, Rating actions, Research and Filings, All selected", () => {
    show("/signal/main/feed/for-you");
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "All",
      "Regulatory cases",
      "News",
      "Rating actions",
      "Research",
      "Filings",
    ]);
    expect(tab("All")).toHaveAttribute("aria-selected", "true");
  });

  it.each([
    ["Regulatory cases", [TESSALY]],
    ["News", [CORVANE, BRIGHTWELL]],
    ["Rating actions", [HALVORSEN]],
    ["All", [CORVANE, TESSALY, HALVORSEN, BRIGHTWELL]],
  ])("%s shows its stories only, in the view's order", (name, expected) => {
    show("/signal/main/feed/for-you");
    fireEvent.click(tab(name));
    expect(tab(name)).toHaveAttribute("aria-selected", "true");
    expect(headlines()).toEqual(expected);
  });

  it("gives the kind empty state for Research", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(tab("Research"));
    noArticles();
    expect(
      screen.getByRole("heading", { level: 2, name: "No stories of this kind here" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Choose All to see every kind.")).toBeInTheDocument();
  });

  it("shows a digest card under All only", () => {
    show("/signal/ai-on/feed/for-you");
    expect(screen.getByText(WEEKLY)).toBeInTheDocument();
    fireEvent.click(tab("News"));
    expect(screen.queryByText(WEEKLY)).not.toBeInTheDocument();
    fireEvent.click(tab("All"));
    expect(screen.getByText(WEEKLY)).toBeInTheDocument();
  });

  it("is operable from the keyboard: arrows move focus, Enter selects", () => {
    show("/signal/main/feed/for-you");
    const all = tab("All");
    all.focus();
    fireEvent.keyDown(all, { key: "ArrowRight" });
    const regulators = tab("Regulatory cases");
    expect(regulators).toHaveFocus();
    fireEvent.keyDown(regulators, { key: "Enter" });
    fireEvent.keyUp(regulators, { key: "Enter" });
    expect(regulators).toHaveAttribute("aria-selected", "true");
    expect(headlines()).toEqual([TESSALY]);
  });
});

describe("the search", () => {
  it("is a field named Search stories with that placeholder", () => {
    show("/signal/main/feed/for-you");
    expect(search()).toHaveAttribute("placeholder", "Search stories");
  });

  it.each([
    ["a headline word, any case", "tESSALY", [TESSALY]],
    ["a summary word", "margin rises", [BRIGHTWELL]],
    ["a source name", "northgate", [HALVORSEN]],
    ["a tag", "DISPOSALS", [TESSALY]],
  ])("matches %s", (_name, query, expected) => {
    show("/signal/main/feed/for-you");
    type(query);
    expect(headlines()).toEqual(expected);
  });

  it("combines with the kind tab", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(tab("News"));
    type("credit ledger");
    expect(headlines()).toEqual([BRIGHTWELL]);
  });

  it("gives the search empty state with the query in the title", () => {
    show("/signal/main/feed/for-you");
    type("zzzz");
    noArticles();
    expect(
      screen.getByRole("heading", { level: 2, name: "No story matches zzzz" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Check the spelling or clear the search.")).toBeInTheDocument();
  });

  it("names the search before the kind when both leave nothing", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(tab("Research"));
    type("zzzz");
    expect(screen.getByRole("heading", { name: "No story matches zzzz" })).toBeInTheDocument();
    expect(screen.queryByText("No stories of this kind here")).not.toBeInTheDocument();
  });

  it("hides a digest card while a search is typed", () => {
    show("/signal/ai-on/feed/for-you");
    type("Corvane");
    expect(screen.queryByText(WEEKLY)).not.toBeInTheDocument();
  });

  it("clears with Escape when it holds text", () => {
    show("/signal/main/feed/for-you");
    type("zzzz");
    fireEvent.keyDown(search(), { key: "Escape" });
    expect(search()).toHaveValue("");
    expect(headlines()).toHaveLength(4);
  });

  it("is focused by the / key, except from another field or while a dialog is open", () => {
    show("/signal/main/feed/for-you");
    fireEvent.keyDown(document.body, { key: "/" });
    expect(search()).toHaveFocus();
    search().blur();
    const other = document.createElement("textarea");
    document.body.append(other);
    other.focus();
    fireEvent.keyDown(other, { key: "/" });
    expect(search()).not.toHaveFocus();
    other.remove();
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    fireEvent.keyDown(document.body, { key: "/" });
    expect(search()).not.toHaveFocus();
    dialog.remove();
  });
});

describe("new stories and Show older", () => {
  it("draws the pill with the delivered label; Show puts the waiting entries on top and removes it", () => {
    show("/signal/main/feed/for-you");
    expect(screen.getByText("4 new stories")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show 4 new stories" }));
    expect(headlines()).toEqual([
      OAKHAVEN,
      PELLANT,
      CLEARANCE,
      AFFIRM,
      CORVANE,
      TESSALY,
      HALVORSEN,
      BRIGHTWELL,
    ]);
    expect(screen.queryByText("4 new stories")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Show 4 new stories/ })).not.toBeInTheDocument();
  });

  it("filters the revealed entries too", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(screen.getByRole("button", { name: "Show 4 new stories" }));
    fireEvent.click(tab("Rating actions"));
    expect(headlines()).toEqual([AFFIRM, HALVORSEN]);
  });

  it("draws no pill where nothing waits", () => {
    show("/signal/main/feed/latest");
    expect(screen.queryByRole("button", { name: /new stor/ })).not.toBeInTheDocument();
  });

  it("draws Show older under the list; it appends the older entries and goes away", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(screen.getByRole("button", { name: "Show older" }));
    expect(headlines()).toEqual([CORVANE, TESSALY, HALVORSEN, BRIGHTWELL, LENMARK, KARSTEN]);
    expect(screen.queryByRole("button", { name: "Show older" })).not.toBeInTheDocument();
  });

  it("draws no Show older when the view has no older entries", () => {
    show("/signal/reader/feed/for-you");
    expect(screen.queryByRole("button", { name: /Show older/ })).not.toBeInTheDocument();
    show("/signal/main/feed/latest");
    expect(screen.queryByRole("button", { name: /Show older/ })).not.toBeInTheDocument();
  });
});

describe("focus after the list grows", () => {
  const headingOf = (headline: string) => screen.getByRole("heading", { level: 2, name: headline });

  it("moves to the first older story after Show older", () => {
    show("/signal/main/feed/for-you");
    const button = screen.getByRole("button", { name: "Show older" });
    button.focus();
    fireEvent.click(button);
    expect(headingOf(LENMARK)).toHaveFocus();
  });

  it("moves to the first story of the list after the pill's Show", () => {
    show("/signal/main/feed/for-you");
    const button = screen.getByRole("button", { name: "Show 4 new stories" });
    button.focus();
    fireEvent.click(button);
    expect(headingOf(OAKHAVEN)).toHaveFocus();
  });

  it("moves to the first newly shown story when a kind filter hides the earlier older ones", () => {
    show("/signal/main/feed/for-you");
    fireEvent.click(tab("Regulatory cases"));
    fireEvent.click(screen.getByRole("button", { name: "Show older" }));
    expect(headingOf(KARSTEN)).toHaveFocus();
  });
});
