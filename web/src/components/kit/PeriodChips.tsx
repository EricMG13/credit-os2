import type { ReactElement } from "react";
import { ToggleChips } from "./ToggleChips";

export type PeriodKind = "FY" | "LTM" | "Quarter";

export interface PeriodChipsProps {
  /** Only the kinds the run holds, in the order FY, LTM, Quarter. */
  kinds: readonly PeriodKind[];
  value: PeriodKind;
  onChange: (kind: PeriodKind) => void;
}

const ORDER: readonly PeriodKind[] = ["FY", "LTM", "Quarter"];

export function PeriodChips({ kinds, value, onChange }: PeriodChipsProps): ReactElement | null {
  const options = ORDER.filter((kind) => kinds.includes(kind)).map((kind) => ({
    value: kind,
    label: kind,
  }));
  return <ToggleChips label="Period" options={options} value={value} onChange={onChange} />;
}

/** FY and LTM compare year on year; Quarter compares with the quarter before. */
export function comparatorFor(kind: PeriodKind): "YoY" | "QoQ" {
  return kind === "Quarter" ? "QoQ" : "YoY";
}
