import { Button } from "@/components/base/buttons/button";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { DerivationTree } from "./DerivationTree";
import { useSourcedTrace } from "./TraceCitations";
import {
  basisOf,
  CAPTION,
  CitedSources,
  TraceBasis,
  TraceClaim,
  TraceSourcePassage,
  withoutBasis,
  type SourcedTrace,
} from "./TraceParts";

/**
 * The sources of one figure, in the reviewer's order: the claim, the passage it rests on with its
 * location, the basis line, how it was derived, and one link into Evidence. The one place audit
 * material shows on a run page.
 */
export function TraceDrawer({
  trace: given,
  evidenceHref,
  isOpen,
  onClose,
  cleanSheet = false,
}: {
  trace: SourcedTrace;
  evidenceHref: string;
  isOpen: boolean;
  onClose: () => void;
  cleanSheet?: boolean;
}) {
  const trace = useSourcedTrace(given);
  const subtitle = cleanSheet
    ? trace.subtitle.replace(/Handoff line (\d+)/g, "Source table row $1")
    : trace.subtitle;
  const rawHeading = cleanSheet
    ? trace.heading.replace(/^(?:Chart data|Map|Events):\s*/i, "")
    : trace.heading;
  const heading =
    cleanSheet && rawHeading
      ? rawHeading.charAt(0).toUpperCase() + rawHeading.slice(1)
      : rawHeading;
  const derivation = withoutBasis(trace.derivation);
  const hasRecordedBasis = basisOf(trace)?.kind === "recorded";
  const emptyDerivation =
    derivation.children.length === 0 && derivation.value?.trim() === "" && !derivation.note;
  return (
    <SlideoutMenu
      className="max-[480px]:pl-0"
      overlayClassName={cleanSheet ? "bg-[rgb(15_23_42/0.36)] backdrop-blur-[2px]" : undefined}
      isOpen={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      isDismissable
      aria-label={trace.title}
    >
      <SlideoutMenu.Header
        closeClassName={
          cleanSheet
            ? "rounded-[var(--cs-radius-chip)] border border-[var(--cs-border-control)] bg-[var(--cs-surface-muted)] text-[var(--cs-ink-secondary)] hover:bg-[var(--cs-surface-well)] hover:text-[var(--cs-ink)]"
            : undefined
        }
      >
        <p className="pr-10 text-caption text-text-tertiary">{subtitle}</p>
        <h2 className="pr-10 text-h4 text-balance wrap-anywhere text-text-primary">{heading}</h2>
      </SlideoutMenu.Header>
      <SlideoutMenu.Content>
        <TraceClaim trace={trace} cleanSheet={cleanSheet} />
        <TraceSourcePassage trace={trace} cleanSheet={cleanSheet} />
        <CitedSources links={trace.sourceLinks ?? []} />
        <TraceBasis trace={trace} cleanSheet={cleanSheet} />
        <div className="flex flex-col gap-1.5 border-t border-border-hairline pt-4">
          <span className={CAPTION}>How it was derived</span>
          {cleanSheet && hasRecordedBasis && emptyDerivation ? (
            <p className="text-small text-text-secondary">
              Direct table value — no separate formula steps recorded.
            </p>
          ) : (
            <DerivationTree node={derivation} cleanSheet={cleanSheet} />
          )}
        </div>
      </SlideoutMenu.Content>
      {/* One forward action: the header's close control and Escape close the drawer. */}
      <SlideoutMenu.Footer className="flex justify-end gap-3">
        <Button href={evidenceHref} onPress={onClose} className="max-[480px]:min-h-11">
          Open in Evidence
        </Button>
      </SlideoutMenu.Footer>
    </SlideoutMenu>
  );
}
