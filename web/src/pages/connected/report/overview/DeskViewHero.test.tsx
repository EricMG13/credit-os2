import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CleanShell } from "../../../../clean-sheet/CleanShell";
import { folder, publication } from "../../export/purposeReport.fixture";
import { resetIqCapabilityForTests, type InputsReply, type LeadingBlock } from "../../iq/api";
import { ReportReader } from "../../ReportLibrary";
import { buildReportView } from "../../reportView";
import { buildIssuerFrontPage } from "../frontPage";
import { IssuerFrontPage } from "../IssuerFrontPage";
import { CallRow } from "./CallRow";
import { DeskViewHero } from "./DeskViewHero";

const pinnedLeader = {
  id: 7,
  rev: 1,
  author: { name: "Leila Jones", initials: "LJ" },
  committedAt: "2026-12-02T11:00:00Z",
  mine: false,
  runAsOf: "2025-11-30",
  runAvailable: true,
  onThisRun: true,
  grade: "Modest OW",
  coverageOwner: true,
};
const leading: LeadingBlock = {
  leader: pinnedLeader,
  comparison: null,
  followers: [],
  withdrawn: [],
};

afterEach(() => {
  cleanup();
  resetIqCapabilityForTests();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("shows the published grade, author, date and pin without reader controls", () => {
  render(<DeskViewHero leading={leading} />);
  expect(screen.getByRole("heading", { name: "Published desk view" })).toBeVisible();
  expect(screen.getByText("Modest OW")).toBeVisible();
  expect(screen.getByText("Leila Jones")).toBeVisible();
  expect(screen.getByText("2 December 2026")).toHaveAttribute("datetime", "2026-12-02");
  expect(screen.getByText("Coverage owner / House view")).toBeVisible();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});

it.each([200, 503])(
  "offers issuer-scoped drafts and honors workspace flags (%i)",
  async (status) => {
    window.history.replaceState(null, "", "/report/Acme#overview");
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.endsWith("/workspace-flags"))
          return Promise.resolve(Response.json({ workspacePreview: false }, { status }));
        expect(url).toBe("/connected/iq/notes?issuer_id=acme");
        return Promise.resolve(
          Response.json({
            notes: [
              { id: 5, issuer_id: "acme", status: "draft", title: "Acme draft" },
              { id: 6, issuer_id: "other", status: "draft", title: "Other draft" },
            ],
          }),
        );
      }),
    );
    const navigateDraft = vi.fn();
    await act(() =>
      Promise.resolve(
        render(
          <CleanShell iq current="library" navigateDraft={navigateDraft}>
            <DeskViewHero
              leading={leading}
              researchIssuer="Acme / Partners"
              researchIssuerKey="id:acme"
            />
          </CleanShell>,
        ),
      ),
    );
    const draft = screen.getByRole("link", { name: "Acme draft" });
    expect(draft).toHaveAttribute("href", "/iq?mode=note&noteId=5");
    fireEvent.click(draft);
    expect(navigateDraft).toHaveBeenCalledExactlyOnceWith("/iq?mode=note&noteId=5");
    expect(screen.queryByRole("link", { name: "Other draft" })).toBeNull();
    if (status === 200)
      expect(screen.getByRole("link", { name: "Open in Research Notes" })).toHaveAttribute(
        "href",
        "/iq?issuer=Acme%20%2F%20Partners",
      );
    else {
      expect(document.querySelector('a[href*="issuer="], a[href*="prompt="]')).toBeNull();
      expect(screen.getByRole("button", { name: /IQ unavailable/ })).toBeVisible();
    }
  },
);

it("labels the model call when a desk view leads and preserves the call landmark", () => {
  const { snapshot, run } = publication("credit_snapshot");
  const view = buildReportView(snapshot, folder, run);
  const { rerender } = render(<CallRow snapshot={snapshot} run={run} view={view} hasDeskView />);
  const call = within(screen.getByRole("region", { name: "The call" }));
  expect(call.getByText("Model second opinion")).toBeVisible();
  rerender(<CallRow snapshot={snapshot} run={run} view={view} />);
  expect(call.queryByText("Model second opinion")).not.toBeInTheDocument();
});

it("keeps the analyst tile mounted and in order across load and refresh failure", async () => {
  const { snapshot, run } = publication("credit_snapshot");
  run.issuerKey = "id:example";
  const draftsUrl = "/connected/iq/notes?issuer_id=example";
  const reply: InputsReply = {
    run: { folder, asOf: run.asOf, latest: true },
    leading,
    canWrite: true,
    canNote: true,
    notes: [],
    reviewed: [],
    withdrawn: [],
  };
  const inputUrl = `/connected/iq/inputs?run=${folder}`;
  let publishInputs!: (response: Response) => void;
  const inputs = new Promise<Response>((resolve) => {
    publishInputs = resolve;
  });
  const readInputs = vi
    .fn(() => Promise.resolve(Response.json({ error: "unavailable" }, { status: 503 })))
    .mockReturnValueOnce(inputs);
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    if (url.endsWith("/workspace-flags"))
      return Promise.resolve(Response.json({ workspacePreview: false }));
    if (url === "/connected/context") return Promise.resolve(Response.json({ iq_inputs: true }));
    if (url === `/connected/snapshot?run=${folder}`) {
      return Promise.resolve(Response.json(snapshot));
    }
    if (url === inputUrl) return readInputs();
    if (url === draftsUrl)
      return Promise.resolve(
        Response.json({
          notes: [{ id: 5, issuer_id: "example", status: "draft", title: "Example draft" }],
        }),
      );
    if (url === "/connected/iq/inputs" && init?.method === "POST") {
      return Promise.resolve(
        Response.json({
          id: "r1",
          rev: 1,
          author: { name: "Analyst", initials: "A" },
          committedAt: "2026-12-02T11:00:00Z",
          mine: true,
        }),
      );
    }
    if (url === "/auth/me") {
      return Promise.resolve(
        Response.json({
          account: {
            id: 3,
            display_name: "Analyst",
            profile_type: "analyst",
            capabilities: { iq_access: true },
          },
        }),
      );
    }
    return Promise.resolve(Response.json({ error: "not found" }, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", `/report/${folder}#overview`);
  render(
    <CleanShell iq current="library">
      <ReportReader id={folder} mode="synthetic" />
    </CleanShell>,
  );
  const overview = within(await screen.findByRole("region", { name: "Overview" }));
  const originalCall = overview.getByRole("region", { name: "The call" });
  const originalDesk = await overview.findByRole("region", { name: "Analyst view" });
  expect(within(originalCall).queryByText("Model second opinion")).not.toBeInTheDocument();
  publishInputs(Response.json(reply));
  const researchLink = await overview.findByRole("link", { name: "Open in Research Notes" });
  expect(researchLink).toBeVisible();
  expect(researchLink).toHaveAttribute("href", "/iq?issuer=Example%20Issuer");
  const desk = overview.getByRole("region", { name: "Analyst view" });
  expect(fetch.mock.calls.map(([url]) => url)).toContain(draftsUrl);
  expect(await within(desk).findByRole("link", { name: "Example draft" })).toHaveAttribute(
    "href",
    "/iq?mode=note&noteId=5",
  );
  const call = overview.getByRole("region", { name: "The call" });
  expect(desk).toBe(originalDesk);
  expect(call).toBe(originalCall);
  expect(desk.compareDocumentPosition(call) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
  expect(within(call).getByText("Model second opinion")).toBeVisible();
  expect(overview.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  expect(fetch.mock.calls.filter(([url]) => url === inputUrl)).toHaveLength(1);

  fireEvent.click(within(desk).getByRole("button", { name: "Reviewed" }));
  expect(await within(desk).findByText("Analyst views could not be loaded")).toBeVisible();
  expect(within(desk).getByRole("button", { name: "Retry" })).toBeVisible();
  expect(within(desk).queryByRole("link", { name: "Open in Research Notes" })).toBeNull();
  expect(desk.compareDocumentPosition(call) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
  expect(within(call).getByText("Model second opinion")).toBeVisible();
});

it("renders the desk view, checked trust axes and tranche calls on the issuer front page", async () => {
  window.history.replaceState(null, "", `/report/${folder}#overview`);
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json({ workspacePreview: false }))),
  );
  const { snapshot, run } = publication("credit_snapshot");
  run.issuerKey = "id:example";
  run.trust_strip = {
    schema_version: "1",
    evidence: {
      deal_stage: "marketed",
      band: "Preliminary",
      core_present: 4,
      core_due: 4,
      supp_present: 0,
      supp_due: 4,
      solvency_core_ok: true,
    },
    grounding: {
      band: "Strong",
      assessable: 16,
      verified_assessable: 15,
      critical_errors: 0,
      material_errors: 0,
      minor_errors: 0,
    },
    readiness: {
      band: "Conditional",
      blocking_count: 0,
      conditional_count: 2,
      blockers: [
        {
          id: "agreement",
          item: "Executed credit agreement pending",
          severity: "conditional",
          module: "CP-4",
          locator: "Terms",
        },
        {
          id: "pricing",
          item: "Final pricing pending",
          severity: "conditional",
          module: "CP-3",
          locator: "Price talk",
        },
      ],
    },
  };
  const creditScore = {
    status: "Provisional",
    composite_score: "3",
    scored_count: 9,
    liquidity_scored: true,
    maturity_scored: true,
  } as const;
  run.tranche_proposals = [
    {
      instrument_id: "5y first-lien loan",
      uncapped_call: "Hold to Buy",
      indicative_badge: "Indicative (Talk)",
      valuation: {
        instrument_id: "5y first-lien loan",
        valuation_band: "Fair",
        wide_band: "Cheap",
      },
      credit_score: creditScore,
    },
    {
      instrument_id: "5y senior unsecured bond",
      uncapped_call: "Hold to Buy",
      indicative_badge: "Indicative (n=4, Talk)",
      valuation: {
        instrument_id: "5y senior unsecured bond",
        valuation_band: "Fair",
        wide_band: "Cheap",
      },
      credit_score: creditScore,
    },
  ];
  const page = buildIssuerFrontPage(buildReportView(snapshot, folder, run), run);
  if (!page) throw new Error("Expected a verified front page");

  const { rerender } = render(<IssuerFrontPage page={page} leading={leading} run={run} />);
  const hero = screen.getByRole("heading", { name: "Published desk view" });
  const model = screen.getByText("Model second opinion");
  expect(hero.compareDocumentPosition(model) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
  const trust = within(screen.getByRole("group", { name: "Trust strip" }));
  expect(trust.getByText("Evidence · Preliminary")).toBeVisible();
  expect(trust.getByText("Grounding · Strong")).toBeVisible();
  expect(trust.getByText("Readiness · Conditional")).toBeVisible();
  const proposals = within(screen.getByRole("list", { name: "Tranche proposals" }));
  const [loan, bond] = proposals.getAllByRole("listitem").map((row) => within(row));
  if (!loan || !bond) throw new Error("Expected loan and bond proposals");
  expect(loan.getByText("5y first-lien loan")).toBeVisible();
  expect(loan.getByText("Hold to Buy")).toBeVisible();
  expect(loan.getByText("Indicative (Talk)")).toBeVisible();
  expect(bond.getByText("5y senior unsecured bond")).toBeVisible();
  expect(bond.getByText("Hold to Buy")).toBeVisible();
  expect(bond.getByText("Indicative (n=4, Talk)")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Open in Research Notes" })).not.toBeInTheDocument();

  await act(() =>
    Promise.resolve().then(() => {
      rerender(<IssuerFrontPage page={page} leading={leading} run={run} canOpenResearchNotes />);
    }),
  );
  expect(screen.getByRole("link", { name: "Open in Research Notes" })).toHaveAttribute(
    "href",
    "/iq?issuer=Example%20Issuer",
  );

  rerender(<IssuerFrontPage page={page} leading={leading} run={run} canOpenResearchNotes print />);
  expect(screen.queryByRole("group", { name: "Trust strip" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Open in Research Notes" })).not.toBeInTheDocument();
});
