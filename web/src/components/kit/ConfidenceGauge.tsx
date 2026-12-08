const SIZE = 64;
const STROKE = 6;
const RADIUS = (SIZE - STROKE) / 2;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

type Tone = "green" | "amber" | "red";

const ARC_CLASS: Record<Tone, string> = {
  green: "stroke-pastel-green-ink",
  amber: "stroke-pastel-amber-ink",
  red: "stroke-pastel-red-ink",
};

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

/**
 * Ring gauge for a module's published confidence score (0 to 100): the score inside the ring and
 * the module's own status word beside it. When the score is 0 with an insufficient-information
 * band (D-05 / W-01), renders a compact neutral pill instead of an empty red ring. Delivery writes
 * no word of its own.
 */
export function ConfidenceGauge({ value, band }: { value: number; band: string }) {
  const word = band.trim();
  const name = word
    ? `Confidence score ${String(value)}, ${word}`
    : `Confidence score ${String(value)}`;
  if (value === 0 && /insufficient/i.test(word)) {
    return (
      <div
        data-gauge
        role="meter"
        aria-label={name}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className="inline-flex w-fit max-w-full flex-wrap items-center gap-1.5 rounded-ds-full border border-border-subtle bg-surface-subtle px-2.5 py-1 text-small font-medium text-text-small-strong"
      >
        <span className="font-semibold text-text-primary tabular-nums">{value}</span>
        <span aria-hidden="true">{" · "}</span>
        <span>{word}</span>
      </div>
    );
  }
  const tone = toneFromWord(word) ?? toneFromValue(value);
  const clamped = Math.max(0, Math.min(100, value));
  const offset = CIRCUMFERENCE * (1 - clamped / 100);
  return (
    <div className="flex items-center gap-2">
      <div
        data-gauge
        role="meter"
        aria-label={name}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className="relative size-16 shrink-0"
      >
        <svg
          width={SIZE}
          height={SIZE}
          viewBox={`0 0 ${String(SIZE)} ${String(SIZE)}`}
          aria-hidden="true"
          className="-rotate-90"
        >
          <circle
            cx={SIZE / 2}
            cy={SIZE / 2}
            r={RADIUS}
            fill="none"
            strokeWidth={STROKE}
            className="stroke-pastel-grey-fill"
          />
          <circle
            data-arc
            cx={SIZE / 2}
            cy={SIZE / 2}
            r={RADIUS}
            fill="none"
            strokeWidth={STROKE}
            strokeLinecap="round"
            strokeDasharray={CIRCUMFERENCE}
            strokeDashoffset={offset}
            className={ARC_CLASS[tone]}
          />
        </svg>
        <span className="absolute inset-0 flex items-center justify-center text-h4 font-semibold text-text-primary tabular-nums">
          {value}
        </span>
      </div>
      {word ? <span className={`text-small font-medium ${WORD_CLASS[tone]}`}>{word}</span> : null}
    </div>
  );
}
