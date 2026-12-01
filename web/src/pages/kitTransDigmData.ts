import type { CreditPath } from "@/components/path/CreditFlow";
import type { WaterfallRow } from "@/pages/connected/report/leads/kit/marks/Waterfall";

// TransDigm FY2024 retained replay, 20261125-162721-01. Raw evidence strings stay in the source pane.
export const filing = "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl";

export const supports = [
  {
    nodes: [
      "Proprietary installed components",
      "Repeat replacement demand",
      "Cash-flow durability",
    ],
    links: ["Management language", "Analyst interpretation"],
  },
] as const satisfies readonly CreditPath[];

export const pressures = [
  {
    nodes: ["Certification requirements", "Supply continuity dependency", "Cash-flow volatility"],
    links: ["Documentary fact", "Analyst interpretation"],
  },
  {
    nodes: [
      "Debt-funded distribution",
      "Reduced retained creditor cushion",
      "Refinancing sensitivity",
    ],
    links: ["Analyst interpretation", "Analyst interpretation"],
  },
] as const satisfies readonly CreditPath[];

export const flowEvidence = [
  "Generate aftermarket consumption over aircraft life",
  "Supports debt-service resilience",
  "Delay substitution of suppliers and inputs",
  "Disruption can delay shipments and cash receipts",
  "Adds obligations without operating assets",
  "Makes operating decline harder to absorb",
] as const;

export const segments = [
  { name: "Power & Control", value: 3941, written: "3941", color: "var(--color-chart-1)" },
  { name: "Airframe", value: 3809, written: "3809", color: "var(--color-chart-2)" },
  { name: "Non-aviation", value: 190, written: "190", color: "var(--color-chart-4)" },
] as const;

export const leverage = [
  { name: "Reported", earnings: "3813", ratio: "6.53", value: 6.53, delta: null },
  { name: "Issuer-adjusted", earnings: "4173", ratio: "5.96", value: 5.96, delta: "–0.57x" },
  { name: "Quality-adjusted", earnings: "3813", ratio: "6.53", value: 6.53, delta: "0.00x" },
] as const;

export const capitalEvents = [
  { date: "2023-11-27", name: "Special dividend", value: "2020", kind: "Dividend" },
  { date: "2024-03-01", name: "FPT acquisition", value: "57", kind: "Acquisition" },
  { date: "2024-05-21", name: "SEI acquisition", value: "171", kind: "Acquisition" },
  { date: "2024-06-06", name: "CPI Electron Device Business", value: "1385", kind: "Acquisition" },
  { date: "2024-07-31", name: "Raptor Scientific", value: "647", kind: "Acquisition" },
  { date: "2024-09-19", name: "Dividend recap financing", value: "3000", kind: "Financing" },
] as const;

export const assumptions = [
  { name: "Revenue growth", values: ["0.10", "0.07", "0.06"] },
  { name: "EBITDA margin", values: ["0.4802", "0.4802", "0.4802"] },
  { name: "Capex / revenue", values: ["0.03", "0.03", "0.03"] },
  { name: "Cash taxes and WC / revenue", values: ["0.1059", "0.1059", "0.1059"] },
  { name: "Interest rate", values: ["0.0613", "0.0613", "0.0613"] },
] as const;

export const downside = [
  {
    name: "Control",
    ratio: "6.53",
    value: 6.53,
    distance: "–1.47x below 8.00x",
    severity: "Below watch",
    tone: "neutral",
  },
  {
    name: "Shipment / mix stress",
    ratio: "8.16",
    value: 8.16,
    distance: "+0.16x over 8.00x",
    severity: "Above watch",
    tone: "warm",
  },
  {
    name: "Deep operating stress",
    ratio: "13.05",
    value: 13.05,
    distance: "+5.05x over 8.00x",
    severity: "Above watch",
    tone: "hot",
  },
] as const;

export const cashBridge: Record<"FY24" | "FY23", readonly WaterfallRow[]> = {
  FY24: [
    { kind: "level", label: "Operating cash flow", value: 2045, text: "2045" },
    { kind: "step", label: "Capital expenditures", value: -165, text: "-165" },
    { kind: "closing", label: "Free cash flow", value: 1880, text: "1880" },
  ],
  FY23: [
    { kind: "level", label: "Operating cash flow", value: 1375, text: "1375" },
    { kind: "step", label: "Capital expenditures", value: -139, text: "-139" },
    { kind: "closing", label: "Free cash flow", value: 1236, text: "1236" },
  ],
};
