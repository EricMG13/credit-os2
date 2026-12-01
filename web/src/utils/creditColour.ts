import { compareDecimal, readDecimal } from "./decimalText";

export function signColour(value: string | null | undefined) {
  const sign = readDecimal(value ?? "")?.n ?? 0n;
  return sign > 0n ? "text-action" : sign < 0n ? "text-worse-mark" : "text-text-secondary";
}

type TemperatureBand = Readonly<{ risk: "higher" | "lower"; warm: string; hot: string }>;

const DEFAULT_BANDS = {
  grossLeverage: { risk: "higher", warm: "5.5", hot: "7.0" },
  netLeverage: { risk: "higher", warm: "5.5", hot: "7.0" },
  interestCover: { risk: "lower", warm: "2.5", hot: "2.0" },
  fcfDebt: { risk: "lower", warm: "5", hot: "0" },
  liquidityCoverage: { risk: "lower", warm: "1.5", hot: "1.0" },
  covenantHeadroom: { risk: "lower", warm: "15", hot: "5" },
} as const;

export type CreditBands = Readonly<Partial<Record<keyof typeof DEFAULT_BANDS, TemperatureBand>>>;

/** Match an exact multiple or percentage, optionally expressed as numerator ÷ denominator. */
export function creditTemperature(
  metric: keyof typeof DEFAULT_BANDS,
  value: string | null | undefined,
  bands: CreditBands = DEFAULT_BANDS,
  denominator = "1",
): "none" | "warm" | "hot" {
  if (value == null) return "none";
  const { risk, warm, hot } = bands[metric] ?? DEFAULT_BANDS[metric];
  const valueDec = readDecimal(value);
  const scale = readDecimal(denominator);
  const warmDec = readDecimal(warm);
  const hotDec = readDecimal(hot);
  if (!valueDec || !scale || scale.n <= 0n || !warmDec || !hotDec) return "none";
  if (compareDecimal(warmDec, hotDec) !== (risk === "higher" ? -1 : 1)) return "none";
  const crossed = (threshold: typeof warmDec) => {
    const order = compareDecimal(valueDec, {
      n: threshold.n * scale.n,
      places: threshold.places + scale.places,
    });
    return risk === "higher" ? order >= 0 : order < 0;
  };
  if (crossed(hotDec)) return "hot";
  return crossed(warmDec) ? "warm" : "none";
}
