import type { ReactElement } from "react";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { cx } from "@/utils/cx";
import { pathwayName } from "../api";
import type { CompletenessChip, CompletenessRecord } from "./adapter";

type Key = "R" | "F" | "C" | "M" | "S";
type Tone = "green" | "amber" | "blue" | "muted" | "unavailable";
type Sig = "ok" | "empty" | "unavailable";
const ASSESSMENT_KEYS = ["R", "F", "C"] as const;
const DESK_KEYS = ["M", "S"] as const;
const CP = /\bCP-(?:[0-8][A-Z]?|DR|L10|MODEL|MEMO)(?:-[A-Z0-9]+)*\b:?\s*/gi;
const TONES: Record<Tone, string> = {
  green: "bg-pastel-green-fill text-pastel-green-ink",
  amber: "bg-pastel-amber-fill text-pastel-amber-ink",
  blue: "bg-pastel-blue-fill text-pastel-blue-ink",
  muted: "bg-surface-subtle text-text-secondary",
  unavailable: "bg-surface-subtle text-text-disabled",
};
const CHIP =
  "relative inline-flex min-h-8 min-w-8 cursor-default items-center justify-center rounded-ds-xs border border-border-hairline px-1.5 text-caption font-semibold outline-focus focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-offset-2";
const m = (tone: Tone, state: string, label: string) => ({ tone, state, label });
const yn = (ok: boolean | undefined, y: string, n: string) =>
  m(ok ? "green" : "unavailable", ok ? "available" : "absent", ok ? y : n);

const DESC: Record<Key, (c?: CompletenessChip, sig?: Sig) => ReturnType<typeof m>> = {
  R: (c) => {
    const s = c?.state ?? "No report published";
    const t: Tone =
      s === "Delivered"
        ? "green"
        : s === "Test preview"
          ? "blue"
          : s === "Partial" || s === "Unverified"
            ? "amber"
            : "unavailable";
    return m(t, s, `Report: ${s}${c?.pathway ? ` (${pathwayName(c.pathway)})` : ""}`);
  },
  F: (c) => {
    if (!c?.withheld && c?.state !== "withheld")
      return yn(c?.available, "Forecast: Published model available", "Forecast: Not available");
    const r = c.reason?.replace(CP, "").trim() ?? "";
    return m("amber", "withheld", r ? `Forecast: Withheld (${r})` : "Forecast withheld");
  },
  C: (c) => yn(c?.available, "Covenants: Legal & covenants available", "Covenants: Not available"),
  M: (c) =>
    c?.state === "unavailable"
      ? m("unavailable", "unavailable", "Market: Pricing unavailable")
      : yn(c?.available, "Market: Matched in RV book", "Market: Not matched"),
  S: (c, sig) => {
    if (sig === "unavailable" || c?.state === "unavailable")
      return m("unavailable", "unavailable", "Signal unavailable");
    const n = c?.count7d ?? 0;
    const msg = `Signal: ${String(n)} update${n === 1 ? "" : "s"} in last 7 days`;
    return c?.available && n > 0
      ? m("green", "available", msg)
      : m("muted", "absent", "Signal: No recent updates");
  },
};

const ASSESSMENT_BASIS = "Representative assessment";
const STAGE_DESC: Readonly<Record<Key, string>> = {
  R: `Published credit report readiness · ${ASSESSMENT_BASIS}`,
  F: `Financial forecast model availability · ${ASSESSMENT_BASIS}`,
  C: `Covenants and legal terms coverage · ${ASSESSMENT_BASIS}`,
  M: "Secondary market pricing match",
  S: "Recent issuer news signal updates",
};

/** Compact 5-chip coverage completeness indicator (R | F | C | M | S). */
export function CompletenessChips({
  record,
  signalState,
}: {
  record: CompletenessRecord;
  signalState?: Sig;
}): ReactElement {
  const chip = (k: Key) => {
    const d = DESC[k](record[k], signalState);
    return (
      <Tooltip key={k} title={d.label} description={STAGE_DESC[k]} placement="top">
        <TooltipTrigger
          aria-label={d.label}
          data-chip={k}
          data-chip-state={d.state}
          data-chip-tone={d.tone}
          className={cx(CHIP, TONES[d.tone])}
        >
          <span title={d.label} className="inline-flex h-full w-full items-center justify-center">
            {k}
          </span>
        </TooltipTrigger>
      </Tooltip>
    );
  };
  return (
    <span className="inline-flex items-center whitespace-nowrap xl:gap-1">
      <span role="group" aria-label={ASSESSMENT_BASIS} className="inline-flex xl:gap-1">
        {ASSESSMENT_KEYS.map(chip)}
      </span>
      {DESK_KEYS.map(chip)}
    </span>
  );
}
