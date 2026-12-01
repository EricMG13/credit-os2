import { reportPath } from "../publishedReport";

export type BadgeTone = "computed" | "neutral" | "warning" | "breach";

const TONE_CLASS: Record<BadgeTone, string> = {
  computed: "cs-cov-badge cs-cov-badge-computed",
  neutral: "cs-cov-badge cs-cov-badge-neutral",
  warning: "cs-cov-badge cs-cov-badge-warning",
  breach: "cs-cov-badge cs-cov-badge-breach",
};

/** Provenance or status badge adhering to clean-sheet non-green status chrome (C1). */
export function StatusBadge({
  tone = "neutral",
  label,
  title,
}: {
  tone?: BadgeTone;
  label: string;
  title?: string;
}) {
  return (
    <span className={TONE_CLASS[tone]} title={title}>
      {label}
    </span>
  );
}

/** Explicit provenance tag for ruled deterministic arithmetic. */
export function ComputedBadge({ whatIf = false, formula }: { whatIf?: boolean; formula?: string }) {
  return (
    <StatusBadge
      tone="computed"
      label={whatIf ? "computed · what-if" : "computed"}
      title={formula}
    />
  );
}

const FILL_CLASS: Record<"accent" | "warning" | "breach" | "neutral", string> = {
  accent: "fill-[var(--cs-accent)]",
  warning: "fill-[var(--color-warning-mark)]",
  breach: "fill-[var(--color-error-mark)]",
  neutral: "fill-[var(--cs-st-neutral)]",
};

/** Zero-inline-style SVG proportion bar for concentration and quota meters. */
export function RatioBar({
  percent,
  tone = "accent",
  label,
}: {
  percent: number;
  tone?: "accent" | "warning" | "breach" | "neutral";
  label: string;
}) {
  const clamped = Number.isFinite(percent) ? Math.max(0, Math.min(100, percent)) : 0;
  return (
    <svg viewBox="0 0 100 8" role="img" aria-label={label} className="cs-cov-bar-svg">
      <rect x={0} y={0} width={clamped} height={8} rx={4} className={FILL_CLASS[tone]} />
    </svg>
  );
}

/** Issuer deep-links to its latest Library report and filtered Library view (OD-02). */
export function IssuerLinks({ name, folder }: { name: string; folder: string | null }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-2 text-caption">
      {folder && (
        <a
          href={reportPath(folder)}
          className="font-medium text-[var(--cs-accent)] underline-offset-2 hover:underline"
        >
          Open report
        </a>
      )}
      <a
        href={`/?q=${encodeURIComponent(name)}`}
        className="text-[var(--cs-ink-secondary)] underline-offset-2 hover:text-[var(--cs-ink)] hover:underline"
      >
        Library
      </a>
    </span>
  );
}
