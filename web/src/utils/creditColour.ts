import { createContext } from "react";
import { compareDecimal, readDecimal } from "./decimalText";

export function signColour(value: string | null | undefined) {
  const sign = readDecimal(value ?? "")?.n ?? 0n;
  return sign > 0n ? "text-pastel-blue-ink" : sign < 0n ? "text-worse-mark" : "text-text-secondary";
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

const BAND_UNIT: Readonly<Record<keyof typeof DEFAULT_BANDS, "x" | "%">> = {
  grossLeverage: "x",
  netLeverage: "x",
  interestCover: "x",
  fcfDebt: "%",
  liquidityCoverage: "x",
  covenantHeadroom: "%",
};

/** The admin's warm and hot bounds as the report reply sends them (react_frontend/market.py). */
export type DeskBands = Readonly<Record<string, readonly number[]>>;

const DESK_KEY: Readonly<Record<keyof typeof DEFAULT_BANDS, string>> = {
  grossLeverage: "leverage",
  netLeverage: "leverage",
  interestCover: "cover",
  fcfDebt: "fcf_debt",
  liquidityCoverage: "liquidity",
  covenantHeadroom: "covenant_headroom",
};

/** The desk's bands as `creditTemperature` reads them: a metric's default stands where no pair is sent. */
export function deskBands(sent: DeskBands | undefined): CreditBands {
  const metrics = Object.keys(DEFAULT_BANDS) as (keyof typeof DEFAULT_BANDS)[];
  return Object.fromEntries(
    metrics.flatMap((metric) => {
      const [warm, hot] = sent?.[DESK_KEY[metric]] ?? [];
      if (warm === undefined || hot === undefined) return [];
      // A multiple's bound is written with at least one decimal, as the defaults are ("7.0x").
      const written = (bound: number) =>
        BAND_UNIT[metric] === "x" && Number.isInteger(bound) ? `${String(bound)}.0` : String(bound);
      const { risk } = DEFAULT_BANDS[metric];
      return [[metric, { risk, warm: written(warm), hot: written(hot) }]];
    }),
  );
}

/** The open report's bands, for a drawing that is not handed its snapshot. */
export const ReportBands = createContext<CreditBands | undefined>(undefined);

export function temperatureBandLabels(
  metric: keyof typeof DEFAULT_BANDS,
  bands: CreditBands = DEFAULT_BANDS,
) {
  const { risk, warm, hot } = bands[metric] ?? DEFAULT_BANDS[metric];
  const unit = BAND_UNIT[metric];
  const [low, high] = risk === "higher" ? [warm, hot] : [hot, warm];
  return {
    warm: `${low}${unit}–${high}${unit}`,
    hot: risk === "higher" ? `${hot}${unit} and above` : `below ${hot}${unit}`,
  };
}

/** The warm or hot mark for a metric, with the band text shown as its tooltip; `null` when no band is crossed or no value is read. */
export function temperatureMark(
  metric: keyof typeof DEFAULT_BANDS,
  value: string | null | undefined,
  bands: CreditBands = DEFAULT_BANDS,
): { level: "warm" | "hot"; band: string } | null {
  const level = creditTemperature(metric, value, bands);
  if (level === "none") return null;
  const labels = temperatureBandLabels(metric, bands);
  return { level, band: level === "hot" ? `${labels.hot}: hot band` : `${labels.warm} warm band` };
}
