import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { SnapshotApp } from "../SnapshotApp";
import type { SnapshotPayload } from "../types";
import { makePayload } from "./payload.fixture";

function draw(change: (payload: SnapshotPayload) => void, mode: "edit" | "reader" = "edit") {
  const payload = makePayload();
  change(payload);
  return render(
    <SnapshotApp
      payload={payload}
      initialAnalyst={{ ...ANALYST, initialMode: mode }}
      pristineDocHtml="<html></html>"
    />,
  );
}

const ANALYST = {
  schema: "credit-snapshot-analyst/1",
  initialMode: "edit",
  thesis: "",
  analystName: "",
  reviewDate: "2026-12-02",
  portfolios: {},
  inputs: {},
  evMultiple: null,
  equityValue: null,
  assumptions: {
    base: { deltas: {}, cashSweep: false },
    downside: { deltas: {}, cashSweep: false },
  },
  manualOverrides: {},
} as const;

afterEach(() => {
  window.history.replaceState(null, "", window.location.pathname);
});

const period = (id: string, group: SnapshotPayload["model"]["periods"][number]["group"]) => ({
  id,
  label: id,
  compactLabel: id,
  group,
  endDate: null,
  yearIndex: null,
});
const cell = (value: string | null) => ({
  value,
  display: value ?? "",
  traceId: null,
  reason: null,
});

function withLeverage(payload: SnapshotPayload, basis: "adj_ebitda" | "structuring_ebitda") {
  const label =
    basis === "structuring_ebitda" ? "Net leverage on Structuring EBITDA" : "Net leverage";
  payload.model.forecastEngine = { ...payload.model.forecastEngine, ebitda_basis: basis };
  payload.model.periods = [
    period("fy25", "historic"),
    period("ltm", "ltm"),
    period("b1", "base"),
    period("d1", "downside"),
  ];
  payload.model.sections = [
    {
      id: "cm",
      title: "Credit metrics",
      rows: [
        {
          id: "nl",
          label,
          display: label,
          style: "",
          groupParentId: null,
          editable: false,
          formatKind: "multiple",
          unit: null,
          cells: { fy25: cell("4.8"), ltm: cell("4.6"), b1: cell("4.2"), d1: cell("5.1") },
        },
      ],
    },
  ];
}

const toTable = (region: string) => {
  fireEvent.click(
    within(screen.getByRole("region", { name: region })).getByRole("button", { name: "Table" }),
  );
};

describe("LeverageChart", () => {
  it("names the basis and lists every period in the table", () => {
    draw((p) => {
      withLeverage(p, "structuring_ebitda");
    });
    const panel = screen.getByRole("region", { name: /Net leverage/ });
    expect(panel).toHaveTextContent("(on Structuring EBITDA)");
    toTable(panel.getAttribute("aria-label") ?? "");
    const table = screen.getByRole("table", { name: /by period/ });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(table).toHaveTextContent("5.1");
    expect(within(panel).getByRole("button", { name: "Table" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("says so when no series exists, with no zeros", () => {
    draw(() => undefined);
    expect(screen.getByText("Net leverage series unavailable")).toBeInTheDocument();
  });
});

describe("EbitdaBridgeChart", () => {
  const bridge = (p: SnapshotPayload) => {
    p.ebitdaBridge = {
      ...p.ebitdaBridge,
      reported: "100",
      realisedAddBacks: [
        { label: "Restructuring", value: "20" },
        { label: "Disposal", value: "-5" },
      ],
      adjEbitda: "115",
      unrealisedAddBacks: [{ label: "Synergies", value: "30" }],
      unclassifiedAddBacks: [],
      structuringEbitda: "145",
    };
  };

  it("keeps unrealised add-backs apart from Adj. EBITDA", () => {
    draw(bridge);
    const panel = screen.getByRole("region", { name: /EBITDA bridge/ });
    toTable("EBITDA bridge");
    const table = within(panel).getByRole("table");
    expect(table).toHaveTextContent("Reported EBITDA");
    expect(table).toHaveTextContent("Adj. EBITDA");
    expect(table).not.toHaveTextContent("Synergies");
    expect(within(panel).getByText("Unrealised: Synergies")).toBeInTheDocument();
    expect(within(panel).getByText("Structuring EBITDA")).toBeInTheDocument();
  });

  it("shows the gap reason, not zero bars", () => {
    draw((p) => {
      p.ebitdaBridge = { ...p.ebitdaBridge, gapReason: "No bridge in the handoff" };
    });
    expect(screen.getByText("No bridge in the handoff")).toBeInTheDocument();
  });
});

describe("BusinessMixCard", () => {
  const long = "A".repeat(300);
  it("expands long prose and draws the mix with a toggle when both exist", () => {
    draw((p) => {
      p.narrative = {
        ...p.narrative,
        businessDescription: { value: long, traceId: "t.profile" },
        segmentMix: [
          { label: "Fixed", value: "60", traceId: "t.profile" },
          { label: "Mobile", value: "40", traceId: "t.profile" },
        ],
        geoMix: [{ label: "UK", value: "100", traceId: "t.profile" }],
      };
    });
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.getByRole("button", { name: "Less" })).toBeInTheDocument();
    expect(screen.getByText("Fixed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Geography" }));
    expect(screen.getByText("UK")).toBeInTheDocument();
  });

  it("draws no donut when there is no mix", () => {
    const { container } = draw(() => undefined);
    expect(screen.getByRole("region", { name: "Business and revenue mix" })).toBeInTheDocument();
    expect(container.querySelector(".recharts-pie")).toBeNull();
    expect(screen.queryByRole("button", { name: "Segment" })).toBeNull();
  });
});

describe("MaturityWallChart", () => {
  it("shows year by seniority amounts, and an empty message with none", () => {
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2028", seniority: "Senior", amount: "500" },
          { year: "2027", seniority: "Senior", amount: "200" },
          { year: "2027", seniority: "Second lien", amount: "50" },
        ],
      };
    });
    toTable("Maturity wall");
    const table = screen.getByRole("table", { name: /Maturity wall/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("202720050");
    expect(rows[2]).toHaveTextContent("2028500");
  });

  it("is empty cleanly", () => {
    draw(() => undefined);
    expect(screen.getByText("No maturities recorded")).toBeInTheDocument();
  });
});

describe("CapitalStructureTable", () => {
  const capital = (p: SnapshotPayload) => {
    p.capitalStructure = {
      ...p.capitalStructure,
      unit: "USD millions",
      ltmAdjEbitda: "100",
      netDebt: "400",
      totalDebt: "450",
      cash: "50",
      financeLeases: "10",
      instruments: [
        {
          id: "tla",
          name: "Term loan A",
          currency: "USD",
          couponMargin: "S+300",
          spreadBps: "300",
          maturity: "2029",
          outstanding: "300",
          structuringMultiple: null,
          multiple: "3.0x",
          figi: null,
          facilityRatings: "B1",
          bid: null,
          ask: null,
          proposedCode: null,
          proposedName: null,
          status: "Held",
          traceId: "t.profile",
        },
      ],
    };
  };
  const field = (name: string) => screen.getByRole("textbox", { name });
  const tableRegion = () => screen.getByRole("region", { name: "Capital structure table" });

  it("solves from an EV multiple, then from equity, and clears", () => {
    draw(capital);
    const table = tableRegion();
    for (const label of [
      "Finance leases",
      "Total debt",
      "Cash",
      "Net debt",
      "Equity (implied)",
      "Enterprise value",
    ]) {
      expect(within(table).getByRole("rowheader", { name: label })).toBeInTheDocument();
    }
    expect(table).toHaveTextContent("–");
    fireEvent.change(field("EV multiple (x)"), { target: { value: "8" } });
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("800");
    expect(within(table).getByRole("row", { name: /Equity \(implied\)/ })).toHaveTextContent("400");
    expect(within(table).getByRole("row", { name: /Term loan A/ })).toHaveTextContent("37.5%");
    fireEvent.change(field("Equity value"), { target: { value: "600" } });
    expect(field("EV multiple (x)")).toHaveValue("");
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("10x");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
    expect(within(table).getByRole("row", { name: /Term loan A/ })).not.toHaveTextContent("%");
  });

  it("leaves a missing facility multiple as a dash and takes FIGI and quotes in Edit mode", () => {
    draw(capital);
    const row = within(tableRegion()).getByRole("row", { name: /Term loan A/ });
    expect(row).toHaveTextContent("3.0x");
    fireEvent.change(field("FIGI Term loan A"), { target: { value: "BBG000" } });
    expect(field("FIGI Term loan A")).toHaveValue("BBG000");
    expect(field("Bid Term loan A")).toBeInTheDocument();
  });

  it("is static in Reader mode", () => {
    draw(capital, "reader");
    expect(screen.queryByRole("textbox", { name: "FIGI Term loan A" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "EV multiple (x)" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
  });
});

describe("RelativeValueSection", () => {
  const row = (name: string, mid: string | null = null) => ({
    name,
    figures: { Maturity: "2029", "3Y DM": "350", Ratings: "B2" },
    bid: null,
    ask: null,
    mid,
    traceId: "t.profile",
  });
  const rv = (p: SnapshotPayload) => {
    p.relativeValue = {
      ...p.relativeValue,
      hasLoans: true,
      indexRow: row("Index"),
      issuerRows: [row("Issuer TLB")],
      peerRows: Array.from({ length: 15 }, (_, i) =>
        row(`Peer ${String(i + 1)}`, i === 0 ? "99.5" : null),
      ),
      totalSelectedPeers: 15,
      valuationPeers: [row("Public comp")],
      marketGap: "No market data after 30 Sep",
    };
  };

  it("shows the index, issuer, top ten peers and the caption", () => {
    draw(rv);
    const table = screen.getByRole("region", { name: "Relative value table" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 1 + 1 + 10);
    expect(within(table).queryByText("Peer 11")).toBeNull();
    expect(
      screen.getByText("Showing top 10 of 15 selected peers; full set on Evidence."),
    ).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Peer 1 / })).toHaveTextContent("99.5computed");
    expect(within(table).getByRole("row", { name: /Peer 2 / })).not.toHaveTextContent("computed");
    expect(screen.getByText("No market data after 30 Sep")).toBeInTheDocument();
  });

  it("keeps valuation peers in their own table", () => {
    draw(rv);
    const peers = screen.getByRole("region", { name: "Valuation peers" });
    expect(within(peers).getByText("Public comp")).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: "Relative value table" })).queryByText(
        "Public comp",
      ),
    ).toBeNull();
  });

  it("is absent with no market and no gap", () => {
    draw(() => undefined);
    expect(screen.queryByRole("region", { name: "Relative value" })).toBeNull();
  });
});

const sources = import.meta.glob<string>(
  [
    "./{Leverage,EbitdaBridge,MaturityWall}Chart.tsx",
    "./{BusinessMixCard,CapitalStructureTable,RelativeValueSection,ChartPrimitives}.tsx",
  ],
  { query: "?raw", import: "default", eager: true },
);

describe("colours", () => {
  it("writes no colour literal, colour function or bold weight under snapshot", () => {
    expect(Object.keys(sources)).toHaveLength(7);
    for (const text of Object.values(sources)) {
      expect(text).not.toMatch(
        /#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla|oklch)\s*\(|\bfont-bold\b/u,
      );
    }
  });
});
