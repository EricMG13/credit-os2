import { screen, within } from "@testing-library/react";
import { fixture, show, showFixture } from "../test-helpers";

const LIVE = ".status-halo, .queued-shimmer, .animate-spin, .feed-rise";
const steps = () =>
  within(within(screen.getByRole("region", { name: "Modules" })).getByRole("list"));
const count = (word: string) => steps().getAllByText(word, { selector: "span" }).length;
const head = () => screen.getByRole("heading", { level: 1 }).parentElement?.parentElement;
const link = (name: string) => screen.getByRole("link", { name });

type Case = {
  id: string;
  word: string;
  role: "alert" | "status";
  title: string;
  text: string;
  action: [string, string];
  alt: [string, string] | null;
  shape: string;
};
const CASES: Case[] = [
  {
    id: "failed",
    word: "Failed",
    role: "alert",
    title: "The run failed",
    text: "Financial analysis stopped after three attempts because the model service returned no usable answer. Two modules finished and are kept.",
    action: ["Open what finished", "#/library/transdigm/activity-failed/overview"],
    alt: null,
    shape: "diamond",
  },
  {
    id: "capped",
    word: "Capped",
    role: "status",
    title: "Run stopped early",
    text: "Nine modules finished and are in the library. Recovery was stopped part-way and three modules did not run.",
    action: ["Open what finished", "#/library/transdigm/activity-capped/overview"],
    alt: ["Start a new run", "#/run/start/no-documents"],
    shape: "triangle",
  },
  {
    id: "rejected",
    word: "Rejected",
    role: "status",
    title: "The run was rejected before it started",
    text: "One document changed after the summary was approved, so the approval no longer matches what would be read.",
    action: ["Back to Documents", "#/run/start/documents"],
    alt: null,
    shape: "cross",
  },
  {
    id: "interrupted",
    word: "Interrupted",
    role: "status",
    title: "The run was interrupted",
    text: "The run stopped at 14:56 while Covenants was running. Five modules finished and are kept.",
    action: ["Open what finished", "#/library/transdigm/activity-interrupted/overview"],
    alt: null,
    shape: "pause bars",
  },
];

describe.each(CASES)("Run activity, $id", (c) => {
  beforeEach(() => showFixture(`/run/activity/${c.id}`));

  it("says the run state in the heading", () => {
    expect(within(head() as HTMLElement).getByText(c.word)).toBeTruthy();
  });

  it("draws the alert with its title, text, shape and actions", () => {
    const alert = screen.getByRole(c.role);
    expect(within(alert).getByText(c.title, { exact: false }).textContent).toBe(
      `${c.word}: ${c.title}`,
    );
    expect(within(alert).getByText(c.text)).toBeTruthy();
    expect(alert.querySelector(`[data-shape="${c.shape}"]`)).not.toBeNull();
    const first = within(alert).getByRole("link", { name: c.action[0] });
    expect(first.getAttribute("href")).toBe(c.action[1]);
    const links = within(alert).getAllByRole("link");
    expect(links).toHaveLength(c.alt === null ? 1 : 2);
    if (c.alt !== null) {
      const second = within(alert).getByRole("link", { name: c.alt[0] });
      expect(second.getAttribute("href")).toBe(c.alt[1]);
      expect(second).toHaveClass("text-text-tertiary");
      expect(second).not.toHaveClass("text-brand-secondary");
    }
    expect(first).toHaveClass("font-semibold", "text-brand-secondary");
    expect(first).not.toHaveClass("underline");
  });

  it("has no Open the library link, no motion and no Stop run", () => {
    expect(screen.queryByRole("link", { name: "Open the library" })).toBeNull();
    expect(document.querySelectorAll(LIVE)).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull();
  });
});

it("keeps a saved failure explanation about bond prices and its recovery action", () => {
  const saved = structuredClone(fixture.slice) as {
    runs: Array<{ id: string; alert: { text: string } }>;
  };
  const failed = saved.runs.find((run) => run.id === "failed");
  if (!failed) throw new Error("The saved failed run is missing from the fixture.");
  failed.alert.text = "Recovery stopped because the filing lists no bond prices.";
  show("/run/activity/failed", saved);
  const alert = within(screen.getByRole("alert"));
  expect(alert.getByText("Recovery stopped because the filing lists no bond prices.")).toBeVisible();
  expect(alert.getByRole("link", { name: "Open what finished" })).toHaveAttribute(
    "href",
    "#/library/transdigm/activity-failed/overview",
  );
});

describe("Run activity, ended modules", () => {
  it("failed: 1 Not assessable and 10 Not run, each Not run saying it did not run", () => {
    showFixture("/run/activity/failed");
    expect(count("Not assessable")).toBe(1);
    expect(count("Not run")).toBe(10);
    expect(steps().getAllByText("Did not run.")).toHaveLength(10);
  });

  it("capped: 1 Not assessable, 3 Not run and a single module progress bar", () => {
    showFixture("/run/activity/capped");
    expect(count("Not assessable")).toBe(1);
    expect(count("Not run")).toBe(3);
    const progress = screen.getByRole("progressbar");
    expect(progress).toHaveAttribute("aria-valuenow", "9");
    expect(progress).toHaveAttribute("aria-valuemax", "13");
  });

  it("interrupted: 7 Not run and 1 Interrupted", () => {
    showFixture("/run/activity/interrupted");
    expect(count("Not run")).toBe(7);
    expect(count("Interrupted")).toBe(1);
  });

  it("rejected: no module ran, elapsed n.a., no module list", () => {
    showFixture("/run/activity/rejected");
    expect(screen.getByRole("heading", { name: "No module ran", level: 3 })).toBeTruthy();
    expect(
      screen.getByText("The run was rejected before it started, so there is nothing to show."),
    ).toBeTruthy();
    const elapsed = screen.getByText("Elapsed").parentElement as HTMLElement;
    expect(within(elapsed).getByText("n.a.")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Modules" })).queryByRole("list")).toBeNull();
  });
});

describe("Run activity, the sentence of a module that did not finish", () => {
  it.each([
    ["failed", "Stopped after three attempts: the model service returned no usable answer."],
    ["capped", "Stopped part-way."],
    ["interrupted", "Was running when the run stopped; its work so far is not kept."],
  ])("%s", (id, sentence) => {
    showFixture(`/run/activity/${id}`);
    expect(steps().getAllByText(sentence)).toHaveLength(1);
  });
});

describe("Run activity, finished", () => {
  beforeEach(() => showFixture("/run/activity/finished"));

  it("has no alert and the Open the library link in the heading", () => {
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
    expect(link("Open the library").getAttribute("href")).toBe(
      "#/library/transdigm/activity-finished/overview",
    );
    expect(head()?.contains(link("Open the library"))).toBe(true);
  });

  it("keeps Not assessable in place among 12 Finished modules", () => {
    expect(count("Not assessable")).toBe(1);
    expect(count("Finished")).toBe(12);
    expect(document.querySelectorAll(LIVE)).toHaveLength(0);
  });
});

describe("Run activity, figures and trail", () => {
  it("draws the summary figures in the body face, not the display face", () => {
    showFixture("/run/activity/running");
    const figure = screen.getByText("5 of 13");
    expect(figure.className).toContain("text-metric");
    expect(figure.className).toContain("tabular-nums");
    expect(figure.className).not.toContain("font-display");
  });

  it("gives the Runs trail link a visible focus ring", () => {
    showFixture("/run/activity/running");
    expect(link("Runs").className).toContain("focus-visible:outline-2");
    expect(link("Runs").className).toContain("outline-brand");
  });
});
