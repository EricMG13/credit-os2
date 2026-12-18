import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { StartRun } from "../StartRun";
import { ReviewSheet } from "./ReviewSheet";
import { hasPinnedAssumptions, readAssumptions, sendableAssumptions } from "./assumptions";
import type { Answers, Context, Summary } from "../api";
import { TEMPLATE, summaryFor } from "./goldenFixtures";
import { chooseControl } from "./testControls";
import { fillDocuments, toContext, toPurpose } from "./connectedTesting";

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
});

const caps: Record<string, string> = {
  ...TEMPLATE.submission_caps_usd,
  credit_screening: "10",
};
const baseContext: Context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic" },
  identity: { issuer_name: "", issuer_id: "" },
};
const emptyAttachments = {
  legal_documents: "none",
  management_bridge: false,
  portfolio_workbook: false,
  prior_case: false,
};
const carriedCp4c = { ev_multiple: "6.5", rationale: "Distressed comps" };

const summary = (
  modules: readonly string[] = ["CP-0", "CP-1", "CP-3", "CP-6"],
  cap = "30",
): Summary =>
  ({
    ...summaryFor(cap, modules),
    items: [],
  }) as unknown as Summary;

function stubService(
  handlers: Record<string, (init?: RequestInit) => unknown>,
  level = "basic",
): { context: Record<string, unknown>; level: string }[] {
  const summaries: { context: Record<string, unknown>; level: string }[] = [];
  const json = (value: unknown) => Promise.resolve(Response.json(value));
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      const { pathname } = new URL(path, "http://service.test");
      const method = init?.method ?? "GET";
      if (path === "/connected/context") return json({ ...baseContext, submission_caps_usd: caps });
      if (path.startsWith("/api/issuers/"))
        return json({ latest_run: "", runs: 0, latest_as_of: "" });
      if (path.startsWith("/api/reference-portfolios")) return json({ portfolios: [] });
      if (path === "/api/submissions" && method === "POST") return json({ id: "d1" });
      if (pathname === "/api/submissions/d1/reading")
        return json({
          documents: [{ source: "a.txt", kind: "annual_report" }],
          ignored: [],
          error: "",
        });
      if (pathname === "/api/submissions/d1/summary") {
        const body = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as {
          context: { run?: { pathway?: string } } & Record<string, unknown>;
          level: string;
        };
        summaries.push(body);
        return json(
          summary(undefined, caps[body.context.run?.pathway ?? "credit_snapshot"] ?? "30"),
        );
      }
      if (Object.hasOwn(handlers, pathname)) return json(handlers[pathname]?.(init));
      if (path === "/api/runs/earlier/inputs")
        return json({
          run: "earlier",
          issuer_id: "northbridge",
          issuer_name: "Northbridge",
          context: handlers.priorContext?.(),
          files: [{ name: "a.txt", size: 5 }],
          level,
          modules: [],
          max_turns: 32,
        });
      throw new Error(`Unexpected request ${method} ${path}`);
    }),
  );
  return summaries;
}

function carriedContext(pathway: string, extra: Record<string, unknown> = {}) {
  return {
    run: { as_of: "2024-12-31", pathway, case_kind: "synthetic" },
    identity: { issuer_name: "Northbridge", issuer_id: "northbridge" },
    valuation: TEMPLATE.valuation,
    assumptions: { ...TEMPLATE.assumptions, cp4c: carriedCp4c },
    attachments: emptyAttachments,
    ...extra,
  };
}

async function openCarriedContext(priorContext: Record<string, unknown>) {
  const summaries = stubService({
    priorContext: () => priorContext,
    "/api/submissions/d1/carry": () => ({ carried: ["a.txt"], kept: [] }),
  });
  render(<StartRun mode="synthetic" navigate={vi.fn()} from="earlier" />);
  expect(await screen.findByText("a.txt")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2025-03-31" } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
  return summaries;
}

async function openFreshAdvancedContext() {
  const filing = new File(["filing"], "a.txt", { type: "text/plain" });
  stubService({ "/api/submissions/d1/files": () => ({ name: "a.txt" }) });
  render(<StartRun mode="synthetic" navigate={vi.fn()} />);
  await fillDocuments(filing, "2025-03-31");
  await toPurpose();
  chooseControl("Run form level", "advanced");
  await toContext();
}

async function switchToBasicContext() {
  fireEvent.click(screen.getByRole("button", { name: "Previous" }));
  await screen.findByRole("heading", { name: "Purpose" });
  chooseControl("Run form level", "basic");
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
}

function openSection(name: RegExp) {
  const closed = screen.queryByRole("button", { name, expanded: false });
  if (closed) fireEvent.click(closed);
}

function recoveryCheckbox() {
  openSection(/^Scenario assumptions\b/u);
  return within(screen.getByRole("region", { name: "Recovery & fulcrum" })).getByRole("checkbox", {
    name: "Pin Recovery & fulcrum",
  });
}

function assumptionsSummaryNode() {
  return screen.getByRole("button", { name: /^Scenario assumptions\b/u });
}

describe("StartRun Basic-vs-Advanced 1:1 visibility and Review edit controls", () => {
  it("draws carried non-default advanced fields at Basic and exposes Edit buttons in ReviewSheet", async () => {
    const summaries = await openCarriedContext(
      carriedContext("credit_snapshot", {
        valuation: { ...TEMPLATE.valuation, peer_source: "none" },
        module_options: { cp3_mode: "clo_screening", cp6_deep_debate: true },
      }),
    );

    expect(screen.getByLabelText("Peer source")).toHaveValue("none");
    expect(screen.getByLabelText("Relative value mode")).toHaveValue("clo_screening");
    openSection(/^Module options\b/u);
    expect(screen.getByRole("checkbox", { name: "Deep Debate" })).toBeChecked();
    expect(recoveryCheckbox()).toBeChecked();
    expect(
      within(screen.getByRole("region", { name: "Recovery & fulcrum" })).getByLabelText(
        "EV multiple",
      ),
    ).toHaveValue("6.5");

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = await screen.findByRole("region", { name: "What will run" });
    expect(summaries).toHaveLength(1);
    for (const label of [
      "Edit valuation and peers",
      "Edit module options",
      "Edit scenario assumptions",
    ]) {
      expect(within(sheet).getByRole("button", { name: label })).toBeInTheDocument();
    }

    fireEvent.click(within(sheet).getByRole("button", { name: "Edit scenario assumptions" }));
    await screen.findByRole("heading", { name: "More context" });
    fireEvent.click(recoveryCheckbox());
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await waitFor(() => {
      expect(summaries).toHaveLength(2);
    });
    expect((summaries[1]?.context.assumptions as Record<string, unknown>).cp4c).toBeNull();
  });

  it("exposes Edit buttons in ReviewSheet after editing at Advanced and switching to Basic", async () => {
    await openFreshAdvancedContext();

    fireEvent.change(screen.getByLabelText("Peer source"), { target: { value: "none" } });
    openSection(/^Module options\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Deep Debate" }));
    openSection(/^Scenario assumptions\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Pin Downside" }));

    await switchToBasicContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));

    fireEvent.click(await screen.findByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = await screen.findByRole("region", { name: "What will run" });
    for (const label of [
      "Edit valuation and peers",
      "Edit module options",
      "Edit scenario assumptions",
    ]) {
      expect(within(sheet).getByRole("button", { name: label })).toBeInTheDocument();
    }

    fireEvent.click(within(sheet).getByRole("button", { name: "Edit valuation and peers" }));
    await screen.findByRole("heading", { name: "More context" });
    expect(screen.getByLabelText("Peer source")).toHaveValue("none");
  });

  it("keeps plain TEMPLATE defaults at Basic without extra Edit buttons in ReviewSheet", () => {
    const plainAnswers: Answers = {
      context: {
        run: { as_of: "2025-12-31", pathway: "credit_snapshot", case_kind: "synthetic" },
        identity: { issuer_name: "Northbridge", issuer_id: "northbridge" },
        valuation: TEMPLATE.valuation,
        assumptions: TEMPLATE.assumptions,
      },
      modules: [],
      max_turns: 32,
      level: "basic",
      model: "gpt",
      effort: "balanced",
      submitted_by: "Ana L",
    };

    render(
      <ReviewSheet
        review={{ answers: plainAnswers, summary: summary(), attachmentNames: {} }}
        accepted={new Set()}
        onAccept={vi.fn()}
        onEdit={vi.fn()}
        onModules={vi.fn()}
        disabled={false}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = screen.getByRole("region", { name: "What will run" });
    // Spec 2026-11-24-redesign-s9-start-run.md ("Everything Submit sends"): at Basic the sheet
    // carries Issuer and documents, Purpose and modules, Context, Issuer details, Context details
    // and Advanced choices, each with its Edit button; Valuation, Module options and Scenario
    // assumptions appear only at Advanced or when carried.
    expect(
      within(sheet)
        .getAllByRole("button", { name: /^Edit / })
        .map((button) => button.textContent),
    ).toEqual([
      "Edit issuer and documents",
      "Edit purpose",
      "Edit context",
      "Edit issuer details",
      "Edit context details",
      "Edit form level",
    ]);
    for (const label of [
      "Edit valuation and peers",
      "Edit module options",
      "Edit scenario assumptions",
    ]) {
      expect(within(sheet).queryByRole("button", { name: label })).toBeNull();
    }
  });

  it("detects pinned assumptions and respects unpinning outside-pathway pins when exposed", () => {
    expect(hasPinnedAssumptions(readAssumptions(undefined))).toBe(false);
    expect(hasPinnedAssumptions(readAssumptions(TEMPLATE.assumptions))).toBe(false);
    const carried = { ...TEMPLATE.assumptions, cp4c: carriedCp4c };
    const loadedForm = readAssumptions(carried);
    expect(hasPinnedAssumptions(loadedForm)).toBe(true);

    const unpinned = { ...loadedForm, cp4c: null };
    expect(sendableAssumptions(unpinned, carried, ["CP-2A"], false).cp4c).toEqual(carried.cp4c);
    expect(sendableAssumptions(unpinned, carried, ["CP-2A"], true).cp4c).toBeNull();
  });

  it("keeps Edit buttons in ReviewSheet when edited at Advanced then returned to default or unpinned on Basic", async () => {
    await openFreshAdvancedContext();

    fireEvent.change(screen.getByLabelText("Peer source"), { target: { value: "none" } });
    fireEvent.change(screen.getByLabelText("Peer source"), { target: { value: "cp_dr_public" } });
    fireEvent.change(screen.getByLabelText("Valuation basis"), { target: { value: "auto" } });
    openSection(/^Scenario assumptions\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Pin Downside" }));
    openSection(/^Scenario assumptions\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Pin Downside" }));

    await switchToBasicContext();
    expect(screen.getByLabelText("Peer source")).toBeInTheDocument();
    openSection(/^Scenario assumptions\b/u);
    expect(screen.getByRole("checkbox", { name: "Pin Downside" })).not.toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = await screen.findByRole("region", { name: "What will run" });
    expect(
      within(sheet).getByRole("button", { name: "Edit valuation and peers" }),
    ).toBeInTheDocument();
    expect(
      within(sheet).getByRole("button", { name: "Edit scenario assumptions" }),
    ).toBeInTheDocument();
  });

  it("keeps Edit scenario assumptions in ReviewSheet and checkbox mounted after unpinning carried cp4c", async () => {
    const summaries = await openCarriedContext(carriedContext("credit_snapshot"));
    expect(assumptionsSummaryNode().textContent).toContain("1 pinned: Recovery & fulcrum");

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Everything Submit sends/u }));
    const sheet1 = await screen.findByRole("region", { name: "What will run" });
    fireEvent.click(within(sheet1).getByRole("button", { name: "Edit scenario assumptions" }));
    await screen.findByRole("heading", { name: "More context" });

    fireEvent.click(recoveryCheckbox());
    expect(recoveryCheckbox()).not.toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await waitFor(() => {
      expect(summaries).toHaveLength(2);
    });
    expect((summaries[1]?.context.assumptions as Record<string, unknown>).cp4c).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /^Everything Submit sends/u }));
    const sheet2 = await screen.findByRole("region", { name: "What will run" });
    expect(
      within(sheet2).getByRole("button", { name: "Edit scenario assumptions" }),
    ).toBeInTheDocument();
  });

  it("shows carried outside-pathway pin in credit_screening summary and keeps its checkbox after uncheck", async () => {
    const summaries = await openCarriedContext(carriedContext("credit_screening"));
    expect(assumptionsSummaryNode().textContent).toContain("1 pinned: Recovery & fulcrum");

    fireEvent.click(recoveryCheckbox());
    expect(recoveryCheckbox()).not.toBeChecked();
    expect(assumptionsSummaryNode().textContent).toContain("None pinned");

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await waitFor(() => {
      expect(summaries).toHaveLength(1);
    });
    expect((summaries[0]?.context.assumptions as Record<string, unknown>).cp4c).toBeNull();
  });
});

it("U20-02 gives one missing-document instruction and preserves the ready transition", async () => {
  stubService({ "/api/submissions/d1/files": () => ({ name: "a.txt" }) });
  render(<StartRun mode="synthetic" navigate={vi.fn()} />);

  const inspect = await screen.findByRole("button", { name: "Inspect documents" });
  const advance = screen.getByRole("button", { name: "Continue to purpose" });
  expect(
    screen.getByRole("button", { name: /Choose files|Click to upload|Add files/u }),
  ).toBeEnabled();
  expect(inspect).toBeDisabled();
  expect(advance).toBeDisabled();
  expect(inspect).toHaveAccessibleDescription(/documents?|files?/iu);
  expect(advance).toHaveAccessibleDescription(/documents?|files?/iu);
  expect(
    screen.getAllByText(
      /\b(?:no documents yet|(?:add|choose|upload) at least one(?: issuer)? (?:document|file))\b/iu,
    ),
  ).toHaveLength(1);

  await fillDocuments(new File(["filing"], "a.txt", { type: "text/plain" }), "2025-03-31");
  expect(inspect).toBeEnabled();
  expect(advance).toBeEnabled();
  expect(screen.getByText("a.txt", { exact: true })).toBeVisible();
  expect(
    screen.getByText(/Continue[^.!?]*(?:reads?|inspects?)[^.!?]*(?:documents?|files?)/iu),
  ).toBeVisible();
  await toPurpose();
});

it("U20-03 makes Advanced available before the pathway cards and reveals eligible Custom", async () => {
  stubService({ "/api/submissions/d1/files": () => ({ name: "a.txt" }) });
  render(<StartRun mode="synthetic" navigate={vi.fn()} />);
  await fillDocuments(new File(["filing"], "a.txt", { type: "text/plain" }), "2025-03-31");
  await toPurpose();

  const levels = within(screen.getByRole("group", { name: "Run form level" }));
  const advanced = levels.getByRole("button", { name: "Advanced" });
  const cards = screen.getByRole("radiogroup", { name: "Pathway" });
  const lite = within(cards).getByRole("radio", { name: "Lite credit assessment" });
  const marketView = screen.getByRole("group", { name: "Market view" });
  expect(within(cards).queryByRole("radio", { name: "Custom selection" })).toBeNull();
  expect(advanced).toBeEnabled();
  expect(advanced.compareDocumentPosition(lite) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(
    advanced.compareDocumentPosition(marketView) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();

  fireEvent.click(advanced);
  expect(advanced).toHaveAttribute("aria-pressed", "true");
  expect(within(cards).getByRole("radio", { name: "Custom selection" })).toBeVisible();
  expect(within(cards).getByRole("radio", { name: "Credit screening" })).toBeVisible();
});
