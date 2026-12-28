import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ReportFindings } from "@/pages/connected/ReportContent";
import { evidenceHref, evidenceToken } from "@/pages/connected/publishedReport";
import type { OutputEntry, PublishedRun, Snapshot } from "@/pages/connected/publishedReport";
import { PublishedSource, PublishedTraceProvider } from "@/pages/connected/report/PublishedTrace";
import { LocalTrace } from "./TraceDrawer";
import { localTrace } from "./TraceParts";

const folder = "s7a";
const entry: OutputEntry = {
  selected: true,
  output: {
    id: "s7a/CP-1B.md",
    module: "CP-1B",
    label: "Earnings changes",
    href: "CP-1B.md",
    sha256: "a".repeat(64),
  },
  sections: [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 3,
      blocks: [
        { type: "text", line: 4, end: 4, text: "Interest cover fell to 2.1x." },
        { type: "text", line: 6, end: 6, text: "Liquidity covers the next maturity." },
      ],
    },
  ],
};
const snapshot: Snapshot = {
  catalogue: { real: [] },
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
};
const run: PublishedRun = {
  folder,
  issuer: "Acme",
  title: entry.output.label,
  period: "FY2025",
  asOf: null,
  pathway: null,
  modules: { [entry.output.module]: { outputs: [entry.output.id], default: entry.output.id } },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: { hashes: [], instructions: [], calls: [], cap: null },
  },
};
const href = (line: number) => evidenceHref(folder, evidenceToken(entry, line));
const root = document.documentElement;

function press(button: HTMLElement) {
  act(() => {
    button.focus();
  });
  fireEvent.click(button);
}

/** jsdom has no animation clock. Supply just the browser's pending completion to React Aria. */
function holdExit(dialog: HTMLElement) {
  const modal = dialog.parentElement;
  const overlay = modal?.parentElement;
  if (!modal || !overlay) throw new Error("Expected the drawer's modal and overlay");
  let finish!: () => void;
  const promise = new Promise<void>((resolve) => {
    finish = resolve;
  });
  for (const node of [modal, overlay]) {
    Object.defineProperty(node, "getAnimations", {
      value: () => [{ playState: "running", finished: promise }],
    });
  }
  return () =>
    act(() => {
      finish();
      return promise;
    });
}

async function gone(dialog: HTMLElement, opener: HTMLElement) {
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  await waitFor(() => expect(opener).toHaveFocus());
}

function sources() {
  render(
    <main className="cs-root">
      <PublishedTraceProvider
        snapshot={snapshot}
        folder={folder}
        entries={[entry]}
        route="overview"
      >
        <PublishedSource name="cover" href={href(4)}>
          Cover
        </PublishedSource>
        <PublishedSource name="liquidity" href={href(6)}>
          Liquidity
        </PublishedSource>
      </PublishedTraceProvider>
    </main>,
  );
  return [
    screen.getByRole("button", { name: "Show sources for cover" }),
    screen.getByRole("button", { name: "Show sources for liquidity" }),
  ] as const;
}

it("keeps the PublishedTrace content, Evidence address and framing through close", async () => {
  const [opener] = sources();
  press(opener);
  const drawer = screen.getByRole("dialog");
  const finish = holdExit(drawer);
  expect(opener).toHaveAttribute("aria-expanded", "true");
  expect(root.dataset.csDrawer).toBe("true");

  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));

  expect(opener).toHaveAttribute("aria-expanded", "false");
  expect(drawer).toBeInTheDocument();
  expect(drawer).toHaveTextContent("Interest cover fell to 2.1x.");
  expect(drawer.querySelector("a[href^='/report/']")).toHaveAttribute("href", href(4));
  expect(root.dataset.csDrawer).toBe("true");
  await finish();
  await gone(drawer, opener);
  expect(root.dataset.csDrawer).toBeUndefined();
});

it("replaces the exiting trace in the same dialog and ignores the interrupted exit", async () => {
  const [first, second] = sources();
  press(first);
  const drawer = screen.getByRole("dialog");
  const finish = holdExit(drawer);
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  expect(drawer).toBeInTheDocument();
  fireEvent.click(second);
  expect(screen.getByRole("dialog")).toBe(drawer);
  expect(drawer).toHaveTextContent("Liquidity covers the next maturity.");
  expect(drawer).not.toHaveTextContent("Interest cover fell to 2.1x.");
  expect(within(drawer).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    href(6),
  );
  expect(second).toHaveAttribute("aria-expanded", "true");
  await finish();
  expect(screen.getByRole("dialog")).toBe(drawer);
  expect(root.dataset.csDrawer).toBe("true");
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(drawer).not.toBeInTheDocument());
  expect(root.dataset.csDrawer).toBeUndefined();
});

it("keeps LocalTrace mounted through close, then returns focus to its control", async () => {
  render(<LocalTrace trace={localTrace("Interest cover", {})} label="Read cover sources" />);
  const opener = screen.getByRole("button", { name: "Read cover sources" });
  press(opener);
  const drawer = screen.getByRole("dialog", { name: "Sources for Interest cover" });
  const finish = holdExit(drawer);
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  expect(drawer).toBeInTheDocument();
  expect(drawer).toHaveTextContent("Interest cover");
  await finish();
  await gone(drawer, opener);
});

function findings(overview: boolean) {
  return render(
    <ReportFindings
      snapshot={snapshot}
      run={run}
      entry={entry}
      entryIndex={0}
      overview={overview}
    />,
  );
}

it("keeps a findings passage and its Evidence address painted until the exit ends", async () => {
  findings(false);
  const opener = screen.getByRole("button", { name: "Show sources for this passage" });
  press(opener);
  const drawer = screen.getByRole("dialog", { name: "Sources for Bottom line" });
  const finish = holdExit(drawer);
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  expect(opener).toHaveAttribute("aria-expanded", "false");
  expect(drawer).toBeInTheDocument();
  expect(drawer).toHaveTextContent("Liquidity covers the next maturity.");
  expect(drawer.querySelector("a[href^='/report/']")).toHaveAttribute("href", href(6));
  await finish();
  await gone(drawer, opener);
});

it("keeps the continuation mounted and findable while its trace control is closed", () => {
  const { container } = findings(true);
  expect(screen.getByText("Earnings view, continued")).toBeVisible();
  const trigger = screen.queryByRole("button", { name: "Earnings view, continued" });
  expect(trigger, "The continuation is an accessible disclosure button").not.toBeNull();
  if (!trigger) throw new Error("Missing continuation button");
  const panelId = trigger.getAttribute("aria-controls");
  const panel = panelId === null ? null : document.getElementById(panelId);
  expect(container.querySelector("details")).toBeNull();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(panel).toHaveTextContent("Liquidity covers the next maturity.");
  expect(screen.queryByRole("button", { name: "Show sources for this passage" })).toBeNull();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("hidden");
  expect(screen.getByRole("button", { name: "Show sources for this passage" })).toBeVisible();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("hidden", "until-found");
});
