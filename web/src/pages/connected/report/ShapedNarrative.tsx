import { ArrowRight } from "@untitledui/icons";
import { useId, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { readerText } from "../publishedReport";
import { citesEvidence, stripInlineMarkers } from "../reportView";
import { plainText, richParts } from "../richText";
import { splitClaim } from "./claimSplit";

export interface ShapedNarrativeProps {
  body: string;
  lead?: string | null;
  pathway?: string | null;
  evidenceHref: string;
  clamp?: boolean | 2 | 3;
  /** False when a surrounding disclosure opens the unclamped paragraph. */
  clampControl?: boolean;
  headlineClassName?: string;
  bodyClassName?: string;
  className?: string;
}

function hasReference(text: string, pathway?: string | null): boolean {
  const plain = plainText(text).replaceAll("`", "").trim();
  return citesEvidence(text, plain, pathway);
}

function sanitizeLead(lead: string | null | undefined, pathway?: string | null): string | null {
  const stripped = stripInlineMarkers(lead ?? "");
  const plain = plainText(stripped).replaceAll("`", "").trim();
  if (!plain || citesEvidence(stripped, plain, pathway)) return null;
  const clean = readerText(stripped, pathway).trim();
  if (!clean || hasReference(clean, pathway)) return null;
  return clean;
}

function ClampedBody({
  body,
  pathway,
  clampLines,
  clampControl,
  bodyClassName,
}: {
  body: string;
  pathway?: string | null;
  clampLines: 2 | 3 | null;
  clampControl: boolean;
  bodyClassName?: string;
}) {
  const shouldClamp = clampLines !== null;
  const threshold = clampLines === 2 ? 150 : 220;
  const clampUtility = clampLines === 2 ? "line-clamp-2" : "line-clamp-3";
  const bodyRef = useRef<HTMLParagraphElement>(null);
  const bodyId = useId();
  const [expanded, setExpanded] = useState(false);
  const isClamped = shouldClamp && !expanded;
  const canExpand = clampControl && shouldClamp;
  const [overflowing, setOverflowing] = useState(() =>
    shouldClamp ? plainText(body).length > threshold : false,
  );

  useLayoutEffect(() => {
    const el = bodyRef.current;
    if (!el || !isClamped) return undefined;

    const measure = () => {
      // The collapsed height is already set by CSS, so this does not invalidate layout.
      const { clientHeight, scrollHeight } = el;
      const overflows =
        clientHeight === 0 && scrollHeight === 0
          ? plainText(body).length > threshold
          : scrollHeight > clientHeight + 2;
      setOverflowing(overflows);
    };

    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => {
      observer.disconnect();
    };
  }, [body, isClamped, threshold]);

  return (
    <>
      <p
        id={bodyId}
        ref={bodyRef}
        className={cx(
          "cs-narrative-body text-body",
          isClamped && clampUtility,
          // A paragraph that fit on screen stays open when the printable column is narrower.
          isClamped && !overflowing && "print:line-clamp-none",
          bodyClassName,
        )}
      >
        {richParts(body, (text) => readerText(text, pathway))}
      </p>
      {canExpand && overflowing && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={bodyId}
          onClick={() => {
            setExpanded((was) => !was);
          }}
          className="inline-flex min-h-8 min-w-8 w-fit cursor-pointer items-center rounded-ds-xs text-small font-medium text-text-link hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
        >
          {expanded ? "Less" : "More"}
        </button>
      )}
    </>
  );
}

/**
 * Claim-first narrative block: promotes an explicit Lead, opening bold clause, or opening
 * sentence above the exact remaining supporting text with a visual clamp guardrail. Evaluates
 * source references before splitting so cited passages never leak outside Evidence.
 */
export function ShapedNarrative({
  body,
  lead,
  pathway,
  evidenceHref,
  clamp = 3,
  clampControl = true,
  headlineClassName,
  bodyClassName,
  className,
}: ShapedNarrativeProps) {
  const cleanLead = sanitizeLead(lead, pathway);
  const trimmedBody = body.trim();
  const cleanBody = stripInlineMarkers(trimmedBody);
  const plainBody = plainText(cleanBody).replaceAll("`", "").trim();
  const citationOnly = trimmedBody !== "" && !plainBody;

  if (citationOnly || hasReference(cleanBody, pathway) || (!cleanBody && !cleanLead)) {
    return (
      <div className={cx("flex min-w-0 flex-col items-start gap-1", className)}>
        <Button
          href={evidenceHref}
          color="link-gray"
          size="sm"
          iconTrailing={ArrowRight}
          className="min-h-8 w-fit"
        >
          Read this passage in Evidence
        </Button>
      </div>
    );
  }

  const split = splitClaim(cleanBody, cleanLead);
  const clampLines: 2 | 3 | null = clamp === false ? null : clamp === 2 ? 2 : 3;

  return (
    <div className={cx("flex min-w-0 flex-col gap-1", className)}>
      {split.headline !== null && (
        <p
          className={cx("text-body font-semibold text-pretty text-text-primary", headlineClassName)}
        >
          {richParts(split.headline, (text) => readerText(text, pathway))}
        </p>
      )}
      {split.body !== "" && (
        <ClampedBody
          key={`${String(clampLines)}:${split.body}`}
          body={split.body}
          pathway={pathway}
          clampLines={clampLines}
          clampControl={clampControl}
          bodyClassName={cx(
            split.headline !== null &&
              split.body.startsWith("**") &&
              "[&>strong:first-child]:font-normal",
            bodyClassName,
          )}
        />
      )}
    </div>
  );
}
