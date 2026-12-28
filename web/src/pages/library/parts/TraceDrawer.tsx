import { useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import {
  SlideoutMenu,
  useDrawerSnapshot,
} from "@/components/application/slideout-menus/slideout-menu";
import { DerivationTree } from "./DerivationTree";
import { TraceNewsPack, useSourcedTrace, useTraceNewsPack } from "./TraceCitations";
import { TraceButton, TraceLegend } from "./TraceControl";
import {
  basisDocumentsDerivation,
  basisOf,
  CAPTION,
  TraceBasis,
  TraceClaim,
  TraceLimitations,
  TraceReferences,
  traceState,
  withoutBasis,
  type SourcedTrace,
} from "./TraceParts";

const framedDrawers = new Set<symbol>();

function CleanSheetFrame() {
  useLayoutEffect(() => {
    const token = Symbol();
    const { dataset } = document.documentElement;
    framedDrawers.add(token);
    dataset.csDrawer = "true";
    return () => {
      framedDrawers.delete(token);
      if (framedDrawers.size === 0) delete dataset.csDrawer;
    };
  }, []);
  return null;
}

/**
 * The sources of one figure: findings, limitations, basis, then source references.
 */
export function TraceDrawer({
  trace: given,
  evidenceHref: givenHref,
  isOpen,
  onClose,
  onDismissed,
  cleanSheet = false,
  frameCleanSheet = false,
}: {
  trace: SourcedTrace | null;
  evidenceHref?: string;
  isOpen: boolean;
  onClose: () => void;
  onDismissed?: () => void;
  cleanSheet?: boolean;
  frameCleanSheet?: boolean;
}) {
  const newsPack = useTraceNewsPack();
  const current = useMemo(
    () => (isOpen && given ? { trace: given, evidenceHref: givenHref, newsPack } : null),
    [given, givenHref, isOpen, newsPack],
  );
  const { snapshot, clear } = useDrawerSnapshot(current);
  const trace = useSourcedTrace(snapshot?.trace);
  if (!trace) return null;
  const evidenceHref = snapshot?.evidenceHref;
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
  const derivedByBasis = basisDocumentsDerivation(trace);
  const hasRecordedBasis =
    basisOf(trace)?.kind === "recorded" || Boolean(trace.notes?.basis?.length) || derivedByBasis;
  const emptyDerivation =
    derivation.children.length === 0 && derivation.value?.trim() === "" && !derivation.note;
  return (
    <TraceNewsPack.Provider value={snapshot?.newsPack ?? null}>
      <SlideoutMenu
        className="max-[480px]:pl-0"
        overlayClassName={cleanSheet ? "bg-overlay/36 backdrop-blur-[2px]" : undefined}
        isOpen={current !== null}
        onDismissed={() => {
          clear();
          onDismissed?.();
        }}
        onOpenChange={(open) => {
          if (!open) onClose();
        }}
        isDismissable
        aria-label={trace.title}
      >
        {frameCleanSheet && <CleanSheetFrame />}
        <SlideoutMenu.Header
          onClose={onClose}
          closeClassName={
            cleanSheet
              ? "rounded-[var(--cs-radius-chip)] border border-[var(--cs-border-control)] bg-[var(--cs-surface-muted)] text-[var(--cs-ink-secondary)] hover:bg-[var(--cs-surface-well)] hover:text-[var(--cs-ink)]"
              : undefined
          }
        >
          {subtitle && <p className="pr-10 text-caption text-text-tertiary">{subtitle}</p>}
          <h2 className="pr-10 text-h4 text-balance wrap-anywhere text-text-primary">{heading}</h2>
        </SlideoutMenu.Header>
        <SlideoutMenu.Content>
          <TraceClaim trace={trace} />
          <TraceLimitations trace={trace} />
          <TraceBasis trace={trace} cleanSheet={cleanSheet} />
          {(!emptyDerivation || (evidenceHref && !trace.notes)) && (
            <div className="flex flex-col gap-1.5 border-t border-border-hairline pt-4">
              <span className={CAPTION}>How it was derived</span>
              {cleanSheet && hasRecordedBasis && emptyDerivation ? (
                <p className="text-small text-text-secondary">
                  {derivedByBasis
                    ? "Derived figure — formula steps follow the calculation basis recorded above."
                    : "Direct table value — no separate formula steps recorded."}
                </p>
              ) : (
                <DerivationTree node={derivation} cleanSheet={cleanSheet} />
              )}
            </div>
          )}
          <TraceReferences
            trace={trace}
            cleanSheet={cleanSheet}
            evidenceHref={evidenceHref}
            onNavigate={onClose}
          />
          <TraceLegend />
        </SlideoutMenu.Content>
        {evidenceHref && (
          <SlideoutMenu.Footer className="flex justify-end gap-3">
            <Button href={evidenceHref} onPress={onClose} className="max-[480px]:min-h-11">
              Open in Evidence
            </Button>
          </SlideoutMenu.Footer>
        )}
      </SlideoutMenu>
    </TraceNewsPack.Provider>
  );
}

/** A pane for reader material without a line address of its own, or local details added to a trace. */
export function LocalTrace({
  trace,
  evidenceHref,
  children,
  label,
}: {
  trace: SourcedTrace;
  evidenceHref?: string;
  children?: ReactNode;
  /** The control's own accessible name, as TraceControl gives it; the pane keeps the trace's title. */
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <TraceButton
        label={label ?? trace.title}
        labelWithState={label === undefined}
        status={traceState(trace)}
        open={() => {
          setOpen(true);
        }}
      >
        {children}
      </TraceButton>
      <TraceDrawer
        trace={trace}
        evidenceHref={evidenceHref}
        isOpen={open}
        onClose={() => {
          setOpen(false);
        }}
      />
    </>
  );
}
