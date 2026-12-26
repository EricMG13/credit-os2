import { ChevronDown } from "@untitledui/icons";
import { useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { TrustStripData } from "@/pages/connected/publishedReport";
import { cx } from "@/utils/cx";
import { Badge } from "./base/badges/badges";

const pill =
  "inline-flex max-w-full items-center gap-1 rounded-ds-full border border-border-hairline px-2 py-1 text-caption";
const focus = "outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";
const muted = "bg-surface-subtle text-text-small-strong";

type Blocker = TrustStripData["readiness"]["blockers"][number];

function documentName(name: string) {
  return name === "Summary terms (summary_terms+)" ? "Summary terms or a fuller agreement" : name;
}

function blockingFirst(a: Blocker, b: Blocker) {
  return Number(b.severity === "blocking") - Number(a.severity === "blocking");
}

const tones = {
  Full: "bg-pastel-green-fill text-pastel-green-ink",
  Working: "bg-pastel-blue-fill text-pastel-blue-ink",
  Preliminary: "bg-pastel-blue-fill text-pastel-blue-ink",
  Sparse: "bg-pastel-amber-fill text-pastel-amber-ink",
  Strong: "bg-pastel-green-fill text-pastel-green-ink",
  Moderate: muted,
  Weak: "bg-pastel-amber-fill text-pastel-amber-ink",
  Unusable: "bg-pastel-red-fill text-pastel-red-ink",
  "Not Assessed": muted,
  Ready: "bg-pastel-green-fill text-pastel-green-ink",
  Conditional: "bg-pastel-amber-fill text-pastel-amber-ink",
  "Not Decidable": "bg-pastel-red-fill text-pastel-red-ink",
};

export function LegacyArchiveBadge() {
  return (
    <Badge size="sm" className="bg-surface-subtle text-caption text-text-small-strong">
      Legacy Archive
    </Badge>
  );
}

export function TrustStrip({
  data,
  compact = false,
  evidenceView = "Evidence",
}: {
  data: TrustStripData;
  compact?: boolean;
  evidenceView?: "Evidence" | "Sources";
}) {
  const { evidence, grounding, readiness } = data;
  const [open, setOpen] = useState(false);
  const detailId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const { blockers, band } = readiness;
  const shown = evidenceView === "Sources" ? blockers.length : 3;
  const more = Math.max(0, blockers.length - shown);
  const readinessClass = cx(pill, tones[band]);
  const readinessLabel = `Readiness · ${band}`;
  const evidenceBand = evidence?.band ?? "Not Assessed";

  function dismiss(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape" || !open) return;
    event.preventDefault();
    event.stopPropagation();
    setOpen(false);
    trigger.current?.focus();
  }

  return (
    <div
      role="group"
      aria-label="Trust strip"
      className={cx("flex min-w-0 flex-col items-start tabular-nums", compact ? "gap-1" : "gap-2")}
    >
      <div className="flex flex-wrap items-center gap-1">
        <span className={cx(pill, tones[evidenceBand])}>Evidence · {evidenceBand}</span>
        <span className={cx(pill, tones[grounding.band])}>Grounding · {grounding.band}</span>
        {blockers.length > 0 ? (
          <button
            ref={trigger}
            type="button"
            aria-controls={detailId}
            aria-expanded={open}
            className={cx(readinessClass, focus, "min-h-8 min-w-8 cursor-pointer hover:underline")}
            onClick={() => {
              setOpen((expanded) => !expanded);
            }}
            onKeyDown={dismiss}
          >
            {readinessLabel}
            <ChevronDown
              aria-hidden="true"
              className={cx("size-4 shrink-0", open && "rotate-180")}
            />
          </button>
        ) : (
          <span className={readinessClass}>{readinessLabel}</span>
        )}
        {data.legacy_archive || data.legacy ? <LegacyArchiveBadge /> : null}
      </div>
      {compact || !evidence ? null : (
        <p className="text-caption text-text-small-strong">
          Core documents {evidence.core_present}/{evidence.core_due} · Supporting{" "}
          {evidence.supp_present}/{evidence.supp_due}
        </p>
      )}
      {!compact && evidence?.missing_due?.length ? (
        <p className="text-caption text-text-small-strong">
          Missing documents · {evidence.missing_due.map(documentName).join(", ")}
        </p>
      ) : null}
      {blockers.length > 0 ? (
        <div
          id={detailId}
          hidden={!open}
          className="w-full rounded-ds-sm border border-border-hairline bg-surface-subtle px-3 py-2"
        >
          {open ? (
            <ul className="max-w-[74ch] space-y-2 text-small text-text-primary">
              {blockers
                .slice()
                .sort(blockingFirst)
                .slice(0, shown)
                .map(({ id, item, severity }) => (
                  <li key={id} className="wrap-break-word">
                    <span className="font-medium">
                      {severity === "blocking" ? "Blocking" : "Conditional"}
                    </span>
                    {" · "}
                    {item}
                  </li>
                ))}
            </ul>
          ) : null}
          {more > 0 ? (
            <a
              href={`#${evidenceView.toLowerCase()}`}
              aria-label={`+${String(more)} more in ${evidenceView}`}
              className={cx(
                "inline-flex min-h-8 min-w-8 items-center rounded-ds-xs text-small font-medium text-action hover:underline",
                focus,
              )}
              onKeyDown={dismiss}
            >
              +{more} more
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
