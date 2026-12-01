// G-28/G-29 (docs/superpowers/design-grill/01-ruling-design-grill.md): the period kinds a module's
// periods hold, in the order FY, LTM, Quarter. A written kind wins; with none, `parsePeriod` reads
// the label, the one reader of the period rule (periodOrder.ts). Nothing is guessed.
import { parsePeriod } from "./periodOrder";

type Kind = "FY" | "LTM" | "Quarter";

const WRITTEN: Record<string, Kind> = { FY: "FY", LTM: "LTM", Q: "Quarter" };
const ORDER: readonly Kind[] = ["FY", "LTM", "Quarter"];

function kindOf(label: string, written: string | null | undefined): Kind | null {
  const word = (written ?? "").trim();
  if (word !== "") return Object.hasOwn(WRITTEN, word) ? (WRITTEN[word] ?? null) : null;
  const parsed = parsePeriod(label);
  if (parsed === null) return null;
  if (parsed.periodClass === "ltm") return "LTM";
  if (parsed.periodClass === "actual" || parsed.periodClass === "forecast") {
    if (parsed.span === "year") return "FY";
    if (parsed.span === "quarter") return "Quarter";
  }
  return null;
}

export function periodKinds(
  periods: readonly { label: string; kind?: string | null }[],
): Kind[] {
  const held = new Set(periods.map((p) => kindOf(p.label, p.kind)));
  return ORDER.filter((kind) => held.has(kind));
}
