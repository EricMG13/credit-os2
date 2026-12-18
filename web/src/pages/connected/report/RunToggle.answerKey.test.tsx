import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { RunHistory } from "./History";
import { RunSwitcher } from "./RunSwitcher";

const RUNS = [
  { folder: "acme-26", asOf: "2026-03-31", label: "31 Mar 2026", month: "Mar-26" },
  { folder: "acme-25", asOf: "2025-03-31", label: "31 Mar 2025", month: "Mar-25" },
  { folder: "acme-24", asOf: "2024-03-31", label: "31 Mar 2024", month: "Mar-24" },
  { folder: "acme 23", asOf: "2023-03-31", label: "31 Mar 2023", month: "Mar-23" },
  { folder: "acme-22", asOf: "2022-03-31", label: "31 Mar 2022", month: "Mar-22" },
  { folder: "acme-21", asOf: "2021-03-31", label: "31 Mar 2021", month: "Mar-21" },
] as const;
const LINKS = [
  "/report/acme-26#overview",
  "/report/acme-25#overview",
  "/report/acme-24#overview",
  "/report/acme%2023#overview",
  "/report/acme-22#overview",
  "/report/acme-21#overview",
];
const NAV = "Runs of this issuer";

afterEach(cleanup);

function fixture(count: number, current: number, preview = false) {
  const selected = RUNS[current];
  if (!selected) throw new Error("Missing selected run in the fixture");
  const runs = RUNS.slice(0, count).map(({ folder, asOf }): PublishedRun => ({
    folder,
    asOf,
    issuer: "Acme",
    issuerKey: "acme",
    title: "Full credit assessment",
    pathway: "credit_snapshot",
    period: "FY2020",
    history: { modules: [], earlierFormat: false, earlierMethods: false },
    modules: {},
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      downloads: [],
      zip: null,
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  }));
  const run = runs[current];
  if (!run) throw new Error("Selected run is outside the fixture");
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: {
      runs: Object.fromEntries(
        // The snapshot order is deliberately oldest first, and keys differ from folder names.
        runs.reverse().map((item) => [`key-${item.folder}`, item]),
      ),
      outputs: {},
      handoffs: {},
      models: [],
    },
    chips: {},
    ...(preview && { preview: { reason: "A test preview." } }),
  };
  return { run, snapshot, selected };
}

function draw(count: number, current: number, prior?: number, preview = false) {
  const { snapshot, run, selected } = fixture(count, current, preview);
  const earlier = prior === undefined ? undefined : RUNS[prior];
  const change = earlier
    ? {
        pack: {
          schema: "cpos-changes/4",
          prior: { run: earlier.folder, as_of: earlier.asOf, pathway: "credit_snapshot" },
          current: { as_of: selected.asOf, pathway: "credit_snapshot" },
        },
      }
    : undefined;
  render(<RunSwitcher snapshot={snapshot} run={run} catalogue={undefined} change={change} />);
  return screen.getByRole("button", { name: `Switch run: Full · ${selected.month}` });
}

function checkToggle(visible: number[], current: number, state = "Finished") {
  const nav = screen.getByRole("navigation", { name: NAV });
  expect(nav.tagName).toBe("NAV");
  const items = within(nav).getAllByRole("link");
  expect(items.map((item) => item.getAttribute("href"))).toEqual(visible.map((i) => LINKS[i]));
  expect(nav.querySelectorAll("[data-motion]")).toHaveLength(1);
  for (const [position, runIndex] of visible.entries()) {
    const item = items[position];
    const fixtureRun = RUNS[runIndex];
    if (!fixtureRun) throw new Error("Missing run in the toggle answer key");
    const isCurrent = runIndex === current;
    expect(item).toBeVisible();
    expect(item?.tabIndex).toBe(0);
    expect(item).toHaveTextContent(
      new RegExp(`Full.*(?:${fixtureRun.month}|${fixtureRun.label})`, "u"),
    );
    expect(item).toHaveAccessibleName(
      `Full credit assessment, ${fixtureRun.label}, ${state}${isCurrent ? " · This run" : ""}`,
    );
    if (isCurrent) {
      expect(item).toHaveAttribute("aria-current", "page");
      expect(item?.querySelector("[data-motion]")).toHaveAttribute("aria-hidden", "true");
    } else {
      expect(item).not.toHaveAttribute("aria-current");
    }
  }
}

async function checkMenu(trigger: HTMLElement, overflow: number[], prior?: number) {
  fireEvent.keyDown(trigger, { key: "ArrowDown" });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const menu = within(await screen.findByRole("menu", { name: /^Switch run(?::|$)/u }));
  if (overflow.length) {
    const published = within(menu.getByRole("group", { name: "Published runs" }));
    const items = published.getAllByRole("menuitem");
    expect(items.map((item) => item.getAttribute("href"))).toEqual(overflow.map((i) => LINKS[i]));
    for (const [position, runIndex] of overflow.entries())
      expect(items[position]).toHaveAccessibleName(
        `Full credit assessment, ${RUNS[runIndex]?.label ?? ""}, Finished`,
      );
  } else {
    expect(menu.queryByRole("group", { name: "Published runs" })).toBeNull();
    expect(menu.queryByText("Published runs")).toBeNull();
  }

  const actions = within(menu.getByRole("group", { name: "Run actions" }));
  expect(menu.getAllByRole("menuitem")).toHaveLength(
    overflow.length + (prior === undefined ? 1 : 2),
  );
  expect(actions.getByRole("menuitem", { name: "All runs of this issuer" })).toHaveAttribute(
    "href",
    "#history",
  );
  const compare = actions.queryByRole("menuitem", { name: "Compare with…" });
  if (prior === undefined) {
    expect(compare).toBeNull();
  } else {
    if (!compare) throw new Error("Missing Compare with… action");
    fireEvent.keyDown(compare, { key: "ArrowRight" });
    const submenu = within(await screen.findByRole("menu", { name: /Compare with/u }));
    expect(submenu.getAllByRole("menuitem")).toHaveLength(1);
    expect(
      submenu.getByRole("menuitem", {
        name: `Full credit assessment, ${RUNS[prior]?.label ?? ""}, Finished`,
      }),
    ).toHaveAttribute("href", "#changes");
  }
}

it("keeps a plain current label and a History action for a single run", async () => {
  const trigger = draw(1, 0);
  expect(screen.queryByRole("navigation", { name: NAV })).toBeNull();
  const plainLabel = screen
    .getAllByText(/^(?:Full · Mar-26|Full credit assessment.*31 Mar 2026)/u)
    .find((node) => !node.closest("a, button"));
  expect(plainLabel, "the single run needs a separate non-interactive label").toBeDefined();
  expect(plainLabel).toBeVisible();
  await checkMenu(trigger, []);
});

it.each([2, 4])("puts all %i runs in the toggle and preserves the comparison", async (count) => {
  const trigger = draw(count, 0, 1);
  checkToggle([0, 1, 2, 3].slice(0, count), 0);
  // The prior is visible inline, and the comparison action must still find it.
  await checkMenu(trigger, [], 1);
});

it("puts the newest four inline and the fifth in the menu", async () => {
  const trigger = draw(5, 3, 4);
  checkToggle([0, 1, 2, 3], 3);
  await checkMenu(trigger, [4], 4);
});

it.each([
  [4, [3, 5]],
  [5, [3, 4]],
] as const)("promotes the run at index %i to the fourth slot", async (current, overflow) => {
  const trigger = draw(6, current);
  checkToggle([0, 1, 2, current], current);
  await checkMenu(trigger, [...overflow]);
});

it("identifies all preview links as Test preview, including the current run", () => {
  draw(2, 0, undefined, true);
  checkToggle([0, 1], 0, "Test preview");
});

it("keeps the full History timeline in descending order when the current run is older", () => {
  const { snapshot, run } = fixture(6, 5);
  render(<RunHistory snapshot={snapshot} run={run} issuer="Acme" />);
  const timeline = within(screen.getByRole("list", { name: "Runs, newest first" }));
  expect(
    timeline
      .getAllByRole("link", { name: "Open overview" })
      .map((link) => link.getAttribute("href")),
  ).toEqual(LINKS);
  const rows = timeline.getAllByRole("listitem");
  expect(rows).toHaveLength(6);
  expect(within(rows[5] as HTMLElement).getByText("This run")).toBeVisible();
  expect(timeline.getAllByText("This run")).toHaveLength(1);
});

it("U17 same-date run choices distinguish published identity inline and in the menu", async () => {
  const { snapshot, run } = fixture(1, 0);
  run.asOf = "2026-11-26";
  const history = { modules: [], earlierFormat: false, earlierMethods: false };
  run.history = {
    ...history,
    firstModelCall: { attempt: 2, started: "2026-11-26T13:15:00Z" },
  };
  // The published summaries carry only their own first call. These timestamps also anchor History.
  const older = [
    { folder: "older-aardvark" },
    { folder: "older-alpha" },
    { folder: "older-zulu" },
    { folder: "twin", started: "2026-11-26T11:38:46.314826+00:00" },
    { folder: "mid", started: "2026-11-26T12:06:41.374957Z" },
  ];
  for (const { folder, started } of older) {
    snapshot.workspace.runs[`stored-${folder}`] = {
      ...run,
      folder,
      history: {
        ...history,
        ...(started && { firstModelCall: { attempt: 1, started } }),
      },
    };
  }
  const change = {
    pack: {
      schema: "cpos-changes/4",
      prior: { run: "twin", as_of: "2026-11-26", pathway: "credit_snapshot" },
      current: { as_of: "2026-11-26", pathway: "credit_snapshot" },
    },
  };
  render(<RunSwitcher snapshot={snapshot} run={run} catalogue={undefined} change={change} />);

  const links = within(screen.getByRole("navigation", { name: NAV })).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "/report/acme-26#overview",
    "/report/mid#overview",
    "/report/twin#overview",
    "/report/older-zulu#overview",
  ]);
  expect(links[0]).toHaveAttribute("aria-current", "page");
  const [mid, twin] = links.slice(1, 3);
  expect.soft(mid).toHaveTextContent("12:06:41.374957");
  expect.soft(mid).toHaveAccessibleName(/12:06:41\.374957/u);
  expect.soft(twin).toHaveTextContent("11:38:46.314826");
  expect.soft(twin).toHaveAccessibleName(/11:38:46\.314826/u);

  fireEvent.keyDown(screen.getByRole("button", { name: /^Switch run:/u }), { key: "ArrowDown" });
  const menu = within(await screen.findByRole("menu", { name: /^Switch run(?::|$)/u }));
  const published = within(menu.getByRole("group", { name: "Published runs" }));
  const overflow = published.getAllByRole("menuitem");
  expect(overflow.map((item) => item.getAttribute("href"))).toEqual([
    "/report/older-alpha#overview",
    "/report/older-aardvark#overview",
  ]);
  expect.soft(new Set(overflow.map((item) => item.textContent)).size).toBe(2);
  const spoken = overflow.map((item) => item.getAttribute("aria-label") ?? item.textContent);
  expect.soft(new Set(spoken).size).toBe(2);
  for (const item of overflow) {
    expect(item).toHaveAccessibleName(/Full credit assessment.*26 Nov 2026.*Finished/u);
    expect(item).not.toHaveTextContent(/older-(?:aardvark|alpha)|\b\d{1,2}:\d{2}\b/u);
    expect(item).not.toHaveAccessibleName(/older-(?:aardvark|alpha)|\b\d{1,2}:\d{2}\b/u);
  }

  fireEvent.keyDown(menu.getByRole("menuitem", { name: "Compare with…" }), { key: "ArrowRight" });
  const compare = within(await screen.findByRole("menu", { name: /Compare with/u }));
  const prior = compare.getByRole("menuitem");
  expect(prior).toHaveAttribute("href", "#changes");
  expect.soft(prior).toHaveAccessibleName(/11:38:46\.314826/u);
});
