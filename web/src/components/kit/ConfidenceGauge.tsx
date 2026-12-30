import type { TrustStripData } from "@/pages/connected/publishedReport";
import { LegacyArchiveBadge, TrustStrip } from "../TrustStrip";

type Tone = "green" | "amber" | "red";

const WORD_CLASS: Record<Tone, string> = {
  green: "text-pastel-green-ink",
  amber: "text-pastel-amber-ink",
  red: "text-pastel-red-ink",
};

function toneFromWord(word: string): Tone | null {
  switch (word.trim().toLowerCase()) {
    case "high":
      return "green";
    case "medium":
      return "amber";
    case "low":
    case "needs work":
      return "red";
    default:
      return null;
  }
}

/** Placeholder bands, used only when the module's word does not name a tone. */
function toneFromValue(value: number): Tone {
  if (value >= 75) return "green";
  if (value >= 50) return "amber";
  return "red";
}

export function ConfidenceGauge({
  value,
  band,
  word,
  trustStrip,
  legacy = false,
}: {
  value?: number;
  band?: string;
  word?: string;
  trustStrip?: TrustStripData;
  legacy?: boolean;
}) {
  if (trustStrip) return <TrustStrip data={trustStrip} compact />;
  if (value === undefined) return null;

  const label = (word ?? band ?? "").trim();
  const tone = /insufficient/i.test(label)
    ? "text-text-small-strong"
    : WORD_CLASS[toneFromWord(label) ?? toneFromValue(value)];
  const name = `Confidence score ${value.toString()}${label ? `, ${label}` : ""}`;

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div
        data-gauge
        role="meter"
        aria-label={name}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className={`inline-flex w-fit max-w-full flex-wrap items-center gap-1 rounded-ds-full border border-border-subtle bg-surface-subtle px-2 py-1 text-small font-medium tabular-nums ${tone}`}
      >
        <span className={label ? "font-semibold text-text-primary" : "font-semibold"}>{value}</span>
        {label ? (
          <>
            <span aria-hidden="true">{" · "}</span>
            <span>{label}</span>
          </>
        ) : null}
      </div>
      {legacy ? <LegacyArchiveBadge /> : null}
    </div>
  );
}
