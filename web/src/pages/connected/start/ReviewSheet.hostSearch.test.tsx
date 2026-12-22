import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Answers, Summary } from "../api";
import { ReviewSheet } from "./ReviewSheet";

afterEach(cleanup);

const answers: Answers = {
  context: {
    run: { as_of: "2025-12-31", pathway: "credit_snapshot", case_kind: "public" },
    identity: { issuer_name: "Northbridge", issuer_id: "northbridge" },
  },
  modules: [],
  max_turns: 32,
  level: "basic",
  model: "gpt",
  effort: "balanced",
  submitted_by: "Ana L",
};

const baseSummary: Summary = {
  error: "",
  digest: "server-approved",
  cap: "30",
  documents: [{ source: "filing.txt", kind: "annual_report" }],
  ignored: [],
  modules: ["CP-0", "CP-DR"],
  items: [],
  omitted: [],
  changes: "first run",
  model: "gpt",
  effort: "balanced",
};

function renderLeaves(next: Partial<Summary> = {}, caseKind: "public" | "private" = "public") {
  render(
    <ReviewSheet
      review={{
        answers: {
          ...answers,
          context: { ...answers.context, run: { ...answers.context.run, case_kind: caseKind } },
        },
        summary: { ...baseSummary, ...next },
      }}
      accepted={new Set()}
      onAccept={vi.fn()}
      onEdit={vi.fn()}
      onModules={vi.fn()}
      disabled={false}
    />,
  );
  return screen.getByRole("region", { name: "What leaves the building" });
}

describe("ReviewSheet host external-search disclosure", () => {
  it("shows external research destinations for a CP-NEWS-only selection", () => {
    const leaves = renderLeaves({
      modules: ["CP-0", "CP-1", "CP-NEWS"],
      web_lookup: true,
      host_search: {
        provider: "tavily",
        provider_label: "Tavily Search",
        provider_status: "configured",
        case_kind: "public",
        destinations: ["Tavily Search", "SEC EDGAR", "Public HTTPS pages"],
        signal_archive: false,
      },
    });
    expect(within(leaves).getByText("Tavily Search + SEC EDGAR")).toBeVisible();
    expect(leaves).toHaveTextContent("Tavily Search, SEC EDGAR, Public HTTPS pages");
    expect(leaves).not.toHaveTextContent("local Signal archive");
  });

  it("shows configured Tavily Search badge, destinations, and local boundary without stale Yahoo or module codes", () => {
    const leaves = renderLeaves({
      web_lookup: true,
      copilot_search:
        "The research module searches via host Search API (Tavily Search), SEC EDGAR, and public HTTPS pages. Only the issuer name and public research queries leave; no uploaded document is sent.",
      host_search: {
        provider: "tavily",
        provider_label: "Tavily Search",
        provider_status: "configured",
        case_kind: "public",
        destinations: ["Tavily Search", "SEC EDGAR", "Public HTTPS pages"],
        signal_archive: false,
      },
    });
    expect(within(leaves).getByText("Tavily Search + SEC EDGAR")).toBeVisible();
    expect(leaves).toHaveTextContent(
      "selected text from your uploaded documents can reach the analysis model through GitHub Copilot",
    );
    expect(leaves).toHaveTextContent(
      "Research destinations: Tavily Search, SEC EDGAR, Public HTTPS pages",
    );
    expect(leaves).toHaveTextContent("Uploaded documents are excluded from research requests");
    expect(leaves).not.toHaveTextContent(/Yahoo Finance|OpenAI|CP-DR|CP-/);
  });

  it("shows configured Tavily private pre-flight blocking and read-only Signal archive note", () => {
    const leaves = renderLeaves(
      {
        web_lookup: true,
        copilot_search:
          "The research module searches via host Search API (Tavily Search), SEC EDGAR, and public HTTPS pages. For this private case, only the issuer name and public research queries leave; uploaded documents, file names, and private financial figures are blocked before any request.",
        host_search: {
          provider: "tavily",
          provider_label: "Tavily Search",
          provider_status: "configured",
          case_kind: "private",
          destinations: ["Tavily Search", "SEC EDGAR", "Public HTTPS pages"],
          signal_archive: true,
        },
      },
      "private",
    );
    expect(within(leaves).getByText("Tavily Search + SEC EDGAR")).toBeVisible();
    expect(leaves).toHaveTextContent(
      "selected text from your uploaded documents can reach the analysis model through GitHub Copilot",
    );
    expect(leaves).toHaveTextContent(
      "checks it against source file names and private figures and blocks detected matches",
    );
    expect(leaves).toHaveTextContent("read the local Signal archive");
    expect(leaves).not.toHaveTextContent(/Yahoo Finance|CP-DR|CP-/);
  });

  it("shows warning badges for unconfigured and unsupported host search providers", () => {
    renderLeaves({
      copilot_search:
        "Host web search API is not configured. The research module uses SEC EDGAR and public HTTPS pages. Only the issuer name and public research queries leave; no uploaded document is sent.",
      host_search: {
        provider: null,
        provider_label: null,
        provider_status: "unconfigured",
        case_kind: "public",
        destinations: ["SEC EDGAR", "Public HTTPS pages"],
        signal_archive: false,
      },
    });
    expect(screen.getByText("Host search API not configured")).toBeVisible();
    cleanup();

    renderLeaves({
      copilot_search:
        "Host web search API provider is unsupported. The research module uses SEC EDGAR and public HTTPS pages. Only the issuer name and public research queries leave; no uploaded document is sent.",
      host_search: {
        provider: null,
        provider_label: null,
        provider_status: "unsupported",
        case_kind: "public",
        destinations: ["SEC EDGAR", "Public HTTPS pages"],
        signal_archive: false,
      },
    });
    expect(screen.getByText("Host search settings unsupported")).toBeVisible();
  });

  it("preserves legacy copilot_search, web_search, web_lookup, and empty gap note", () => {
    const legacyCopilot = renderLeaves({
      copilot_search: "Copilot web search is unavailable for this run.",
    });
    expect(
      within(legacyCopilot).getByText("Copilot web search is unavailable for this run."),
    ).toBeVisible();
    cleanup();

    const legacyWebSearch = renderLeaves({ web_search: true });
    expect(
      within(legacyWebSearch).getByText(/The research module will search the web\./),
    ).toBeVisible();
    cleanup();

    const legacyLookup = renderLeaves({ web_lookup: true });
    expect(
      within(legacyLookup).getByText(/The research module may read Yahoo Finance pages\./),
    ).toBeVisible();
    cleanup();

    const both = renderLeaves({ web_lookup: true, web_search: true });
    expect(both).toHaveTextContent("OpenAI’s search");
    expect(both).toHaveTextContent("Yahoo Finance");
    cleanup();

    const off = renderLeaves({ web_lookup: false, web_search: false });
    expect(off).toHaveTextContent("External research requests are switched off");
    expect(off).toHaveTextContent("through GitHub Copilot");
    cleanup();

    const empty = renderLeaves({ modules: ["CP-0"], web_search: true });
    expect(empty).toHaveTextContent("through GitHub Copilot");
    expect(empty).not.toHaveTextContent("OpenAI");
    expect(within(empty).getByText("This run has no external research module.")).toBeVisible();
  });
});
