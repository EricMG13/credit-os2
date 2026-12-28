import { ArrowRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { ShapedNarrative } from "../ShapedNarrative";
import type { Passage } from "./read";

/**
 * Renders an Overview narrative passage openly as a claim-first shaped block (`ShapedNarrative`),
 * or links directly to Evidence when the passage cites a source.
 */
export function OverviewPassage({
  passage,
  href,
  pathway,
  clamp = 3,
  headlineClassName,
  bodyClassName,
  className,
}: {
  passage: Passage;
  href: string;
  pathway?: string | null;
  clamp?: boolean | 2 | 3;
  headlineClassName?: string;
  bodyClassName?: string;
  className?: string;
}) {
  if (passage.text === null) {
    return (
      <Button
        href={href}
        color="link-gray"
        size="sm"
        iconTrailing={ArrowRight}
        className="min-h-8 w-fit"
      >
        Read this passage in Evidence
      </Button>
    );
  }
  return (
    <ShapedNarrative
      body={passage.markdown ?? passage.text}
      lead={passage.lead}
      pathway={pathway}
      evidenceHref={href}
      clamp={clamp}
      headlineClassName={headlineClassName}
      bodyClassName={bodyClassName}
      className={className}
    />
  );
}
