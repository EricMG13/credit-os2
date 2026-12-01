import { ArrowRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import type { Passage } from "./read";

/** Retained writing may lack a short lead. Keep quantified prose behind the disclosure so the
 * overview's structured values remain its visible figures. */
const QUANTIFIED =
  /(?:[$£€]\s*\d|\b[A-Z]{3}\s+\d|\b\d[\d,.]*\s*(?:x\b|%|bps\b|million\b|billion\b))/u;

export function OverviewPassage({
  passage,
  href,
  className,
}: {
  passage: Passage;
  href: string;
  className: string;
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
  if (!lead && (text === null || !QUANTIFIED.test(text)))
    return text === null ? body : <p className={className}>{text}</p>;
  return (
    <details className="min-w-0">
      <summary
        className={
          lead
            ? `cursor-pointer ${className}`
            : "min-h-8 cursor-pointer text-small font-medium text-text-primary"
        }
      >
        {lead || "Read the module's text"}
      </summary>
      <div className="mt-2">{body}</div>
    </details>
  );
}
