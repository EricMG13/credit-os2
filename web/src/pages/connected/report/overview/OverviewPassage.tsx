import { ArrowRight, ChevronDown } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import type { Passage } from "./read";

/**
 * A paragraph with a lead is drawn as the lead, opening to the paragraph. One without is open,
 * unless the caller names a `control` for it (the section heading, redesign spec §3.1).
 */
export function OverviewPassage({
  passage,
  href,
  className,
  control,
}: {
  passage: Passage;
  href: string;
  className: string;
  control?: string;
}) {
  const { lead, text } = passage;
  const body =
    text === null ? (
      <Button href={href} color="link-gray" size="sm" iconTrailing={ArrowRight}>
        Read this passage in Evidence
      </Button>
    ) : (
      <p className="reading-copy text-body text-text-primary">{text}</p>
    );
  const label = lead || (text === null ? undefined : control);
  if (!label) return text === null ? body : <p className={className}>{text}</p>;
  return (
    <details className="group min-w-0">
      <summary
        className={
          lead
            ? `inline-flex min-h-8 items-center gap-1 cursor-pointer list-none [&::-webkit-details-marker]:hidden ${className}`
            : "inline-flex min-h-8 items-center gap-1 cursor-pointer list-none [&::-webkit-details-marker]:hidden text-small font-medium text-text-primary"
        }
      >
        {label}
        <ChevronDown
          aria-hidden="true"
          className="size-4 shrink-0 text-current motion-safe:transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="mt-2">{body}</div>
    </details>
  );
}
