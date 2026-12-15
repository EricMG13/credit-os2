import {
  useRef,
  type MouseEvent,
  type RefObject,
  type SubmitEvent,
  type SyntheticEvent,
} from "react";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { Stepper } from "../../run/start/Stepper";
import { Bento, Tile } from "../report/overview/Tile";
import { pathwayName } from "../api";
import { ErrorNotice, heading } from "../layout";
import { selectedRunPair } from "./contextSummary";
import { moduleReadiness } from "./moduleReadiness";
import { ReadinessRail, type ReadinessSource } from "./ReadinessRail";
import { copilotEfforts, copilotPairVerified, refusalLines } from "./plain";
import {
  PREFLIGHT_GUIDANCE,
  type FormStep,
  STEPPER_STEPS,
  STEP_TOTAL,
  FORM_STEP_KEYS,
  PURPOSE_GUIDANCE_NO_COSTS,
  STEP_GUIDANCE,
  EARNINGS_CONTEXT_GUIDANCE,
  type Review,
  type IntakeView,
  type ReadinessRow,
} from "./intake";
import { DocumentFields } from "./DocumentsStep";
import { PurposeFields } from "./PurposeStep";
import { CUSTOM } from "./customSelection";
import { ContextFields } from "./ContextStep";
import { ReviewConfirmation } from "./ReviewStep";
import { HEADING_FOCUS, focusStep, invalidMessage, openHolders, type FieldKey } from "./fields";

function StepFields({
  view,
  folderInput,
}: {
  view: IntakeView;
  folderInput: RefObject<HTMLInputElement | null>;
}) {
  switch (view.step) {
    case "documents":
      return <DocumentFields view={view} folderInput={folderInput} />;
    case "purpose":
      return <PurposeFields view={view} />;
    case "context":
      return <ContextFields view={view} />;
  }
}

/** At least 32 px tall everywhere, 44 px at phone width. */
const TARGET = "min-h-8 max-[480px]:min-h-11";

type IntakePanelsProps = {
  step: FormStep;
  review?: Review;
  error: string;
  otherProblems: readonly string[];
  accepted: Set<string>;
  approved: boolean;
  checksComplete: boolean;
  busy?: "review" | "submit" | "documents" | "copy";
  submitUncertain: boolean;
  capText: string | null;
  cap: number | null;
  synthetic: boolean;
  view: IntakeView;
  folderInput: RefObject<HTMLInputElement | null>;
  title: string;
  previous: FormStep | null;
  next: string;
  readiness: ReadinessRow[];
  focusHeading: boolean;
  onAccept: (ids: readonly string[], checked: boolean) => void;
  onApprove: (value: boolean) => void;
  onEdit: (step: FormStep) => void;
  onModules: (modules: string[]) => void;
  onSubmit: () => void;
  onAdvance: (event: SubmitEvent<HTMLFormElement>) => void;
  onPrevious: () => void;
};

/** Refusal lines in the screen's own words: one as a sentence, several as a list. */
function RefusalNotice({ lines }: { lines: readonly string[] }) {
  const [only] = lines;
  return (
    <ErrorNotice>
      {lines.length === 1 ? (
        only
      ) : (
        <ul className="list-disc pl-5">
          {lines.map((line, position) => (
            <li key={position}>{line}</li>
          ))}
        </ul>
      )}
    </ErrorNotice>
  );
}

/** What the rail's cap is: a custom run's is an estimate until its summary issues the cap. */
function capTitle(synthetic: boolean, estimated: boolean, step: FormStep, reviewed: boolean) {
  if (synthetic) {
    return !reviewed && step === "documents"
      ? "Default paid-run cap (set at Step 2)"
      : "Configured cap for paid runs";
  }
  if (estimated) return "Estimated cap from earlier runs";
  if (!reviewed && step === "documents") return "Default spending cap (set at Step 2)";
  return "Spending cap for this run";
}

export function IntakePanels(props: IntakePanelsProps) {
  const {
    step,
    review,
    error,
    otherProblems,
    accepted,
    approved,
    checksComplete,
    busy,
    submitUncertain,
    capText,
    cap,
    synthetic,
    view,
    folderInput,
    title,
    previous,
    next,
    readiness: formReadiness,
    focusHeading,
    onAccept,
    onApprove,
    onEdit,
    onModules,
    onSubmit,
    onAdvance,
    onPrevious,
  } = props;
  const shownCap = cap && capText ? capText : null;
  const catalogue = view.copilotModels;
  const reviewOnly =
    !synthetic &&
    catalogue !== undefined &&
    !Object.keys(catalogue).some((model) => copilotEfforts(catalogue, model).length > 0);
  const selected = review?.answers ?? selectedRunPair(view);
  const modelVerified =
    review?.summary.copilot_verified !== false &&
    copilotPairVerified(catalogue, selected.model, selected.effort);
  const readiness = synthetic
    ? formReadiness
    : [
        ...formReadiness,
        {
          label: "Verified model and effort",
          met: modelVerified,
          detail: reviewOnly
            ? "Service preflight required"
            : modelVerified
              ? undefined
              : "Select a verified pair",
        },
      ];
  const capLabel = synthetic ? "Paid-run cap" : "Cap";
  const counted = `${String(readiness.filter((row) => row.met).length)} of ${String(readiness.length)} ready`;
  const ready =
    view.showCosts !== false ? `${counted} · ${capLabel} ${shownCap ?? "unavailable"}` : counted;
  const planned = view.modules.length ? view.modules : view.requested;
  const checked = review?.summary ?? view.checked;
  const source: ReadinessSource = review ? "review" : view.checked ? "last" : "unchecked";
  return (
    <div className="mt-2">
      <Bento>
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-12 xl:col-span-8">
          <Tile span={12} label="Progress" className="cs-ops-step @container gap-3 py-4 sm:py-4">
            <Stepper
              step={review ? "start" : step}
              steps={STEPPER_STEPS.map((item) =>
                item.key === "context" && view.earnings
                  ? { ...item, note: "Periods required" }
                  : item.key === "start" && synthetic
                    ? { ...item, note: "No-cost test" }
                    : item,
              )}
              onSelect={
                busy === undefined && !submitUncertain
                  ? (key) => {
                      onEdit(key as FormStep);
                    }
                  : undefined
              }
            />
            <p className="text-caption text-text-tertiary tabular-nums @[620px]:hidden">
              {review
                ? `Step ${String(STEP_TOTAL)} of ${String(STEP_TOTAL)} · Review and start`
                : `Step ${String(FORM_STEP_KEYS.indexOf(step) + 1)} of ${String(STEP_TOTAL)} · ${title}`}
            </p>
          </Tile>
          {reviewOnly && !review && step === "documents" && (
            <div className="grid gap-1 rounded-ds-lg border border-border-subtle bg-surface-card p-4">
              <h2 className="text-small font-medium text-text-primary">Review only</h2>
              <p className="text-small text-text-secondary">{PREFLIGHT_GUIDANCE}</p>
            </div>
          )}
          {error && !review && <RefusalNotice lines={refusalLines(error, view.run.pathway)} />}
          <p role="status" className="text-small text-text-secondary empty:hidden">
            {view.changeNotice}
          </p>
          {otherProblems.length > 0 && <RefusalNotice lines={otherProblems} />}
          {review ? (
            <ReviewConfirmation
              review={review}
              accepted={accepted}
              approved={approved}
              checksComplete={checksComplete}
              busy={busy}
              error={error}
              submitUncertain={submitUncertain}
              capText={capText}
              capAvailable={view.showCosts === false || Boolean(cap)}
              showCosts={view.showCosts}
              synthetic={synthetic}
              modelVerified={modelVerified}
              reviewOnly={reviewOnly}
              ready={ready}
              idNote={view.idNote}
              onAccept={onAccept}
              onApprove={onApprove}
              onEdit={onEdit}
              onModules={onModules}
              onSubmit={onSubmit}
            />
          ) : (
            <InputStepForm
              view={view}
              folderInput={folderInput}
              title={title}
              previous={previous}
              next={next}
              ready={ready}
              focusHeading={focusHeading}
              onAdvance={onAdvance}
              onPrevious={onPrevious}
            />
          )}
        </div>
        <ReadinessRail
          rows={readiness}
          cap={shownCap}
          showCap={view.showCosts !== false}
          capTitle={capTitle(
            synthetic,
            view.run.pathway === CUSTOM && !review,
            step,
            review !== undefined,
          )}
          pathway={pathwayName(view.run.pathway)}
          modules={moduleReadiness(planned, checked, view.run.pathway)}
          source={source}
          stagesInReview={review !== undefined}
        />
      </Bento>
    </div>
  );
}

function InputStepForm({
  view,
  folderInput,
  title,
  previous,
  next,
  ready,
  focusHeading,
  onAdvance,
  onPrevious,
}: {
  view: IntakeView;
  folderInput: RefObject<HTMLInputElement | null>;
  title: string;
  previous: FormStep | null;
  next: string;
  ready: string;
  focusHeading: boolean;
  onAdvance: (event: SubmitEvent<HTMLFormElement>) => void;
  onPrevious: () => void;
}) {
  const blocked = view.step === "documents" && !view.canRead;
  const invalid = useInvalidControls(view.markInvalid);
  return (
    <Tile span={12} label={`${title} step`} className="cs-ops-card">
      <form
        onInvalidCapture={invalid.onInvalid}
        onClickCapture={invalid.onClick}
        onMouseDownCapture={invalid.onMouseDown}
        onSubmit={(event) => {
          onAdvance(event);
        }}
        className="grid min-w-0 grid-cols-1 gap-5"
      >
        <div className="grid gap-1">
          <h2
            key={view.step}
            ref={focusHeading ? focusStep : undefined}
            tabIndex={-1}
            className={`${heading} ${HEADING_FOCUS}`}
          >
            {title}
          </h2>
          <p className="reading-copy text-body text-text-secondary">
            {view.step === "context" && view.earnings
              ? EARNINGS_CONTEXT_GUIDANCE
              : view.step === "purpose" && view.showCosts === false
                ? PURPOSE_GUIDANCE_NO_COSTS
                : STEP_GUIDANCE[view.step]}
          </p>
        </div>
        <fieldset
          disabled={view.busy !== undefined}
          className="grid min-w-0 grid-cols-1 items-start gap-4 sm:grid-cols-2"
        >
          <StepFields view={view} folderInput={folderInput} />
        </fieldset>
        <p className="text-caption text-text-tertiary tabular-nums xl:hidden">{ready}</p>
        <div className="flex flex-wrap items-center gap-3">
          {previous && (
            <Button
              color="secondary"
              className={TARGET}
              isDisabled={view.busy !== undefined}
              onPress={onPrevious}
            >
              Previous
            </Button>
          )}
          {view.problem && (
            <Button
              color="link-destructive"
              size="sm"
              className={cx("max-w-full text-left whitespace-normal", TARGET)}
              onPress={view.focusProblem}
            >
              {`${String(1 + view.problem.also.size)} ${view.problem.also.size ? "problems" : "problem"} to fix: ${view.problem.message}`}
            </Button>
          )}
          <div className="ml-auto flex flex-wrap items-center justify-end gap-3">
            {blocked && (
              <p id="run-step-blocker" className="text-small text-text-secondary">
                Add at least one document to continue.
              </p>
            )}
            <Button
              type="submit"
              className={TARGET}
              aria-describedby={blocked ? "run-step-blocker" : undefined}
              isDisabled={view.busy !== undefined || blocked}
            >
              {view.busy === "review" ? "Preparing review…" : next}
            </Button>
          </div>
        </div>
      </form>
    </Tile>
  );
}

type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
type Check = { first: Control; marks: [FieldKey, string][]; worded: boolean };

/**
 * The browser checks the step's controls when it is sent and fires `invalid` on each one that
 * fails, in document order, within one task (running microtasks between them). One check is
 * gathered until that task ends. When its first failing control is one the page has words for,
 * every failing control's bubble is cancelled and each one the page has words for is marked
 * with them; the first takes the focus, which opens its section (only its section: the sections
 * are exclusive, so opening another would close it). When the first is one the page has no
 * words for, its section is opened so the browser's own bubble can show there. The step is not
 * sent either way. A double click's second click, landing on a section's heading as the page
 * moves, is ignored for a moment after a check.
 */
function useInvalidControls(
  markInvalid: (marks: readonly (readonly [FieldKey, string])[]) => void,
) {
  const check = useRef<Check | undefined>(undefined);
  const checkedAt = useRef(0);
  const onInvalid = (event: SyntheticEvent<HTMLFormElement>) => {
    const control = event.target;
    if (!(
      control instanceof HTMLInputElement ||
      control instanceof HTMLSelectElement ||
      control instanceof HTMLTextAreaElement
    ))
      return;
    const field = control.dataset.field as FieldKey | undefined;
    const message = field && invalidMessage(field, control);
    if (!check.current) {
      const worded = Boolean(field && message);
      check.current = { first: control, marks: [], worded };
      checkedAt.current = Date.now();
      if (!worded) {
        openHolders(control);
        control.focus();
      }
      setTimeout(() => {
        const done = check.current;
        check.current = undefined;
        if (done?.worded) markInvalid(done.marks);
      }, 0);
    }
    if (!check.current.worded) return;
    event.preventDefault();
    // One mark per field: a second check in the same task (a double click) adds no repeat.
    if (field && message && !check.current.marks.some(([marked]) => marked === field))
      check.current.marks.push([field, message]);
  };
  // The second press of a double click, landing on a section heading as the page moves: its
  // mousedown would move the focus there and its click would close the section.
  const onSecondPress = (event: MouseEvent<HTMLFormElement>) => {
    const recent = Date.now() - checkedAt.current < 600;
    if (!recent || event.detail < 2 || !(event.target instanceof Element)) return;
    const trigger = event.target.closest("button[aria-controls][aria-expanded]");
    const panelId = trigger?.getAttribute("aria-controls");
    if (!panelId || !document.getElementById(panelId)?.hasAttribute("data-motion")) return;
    event.preventDefault();
    event.stopPropagation();
  };
  return { onInvalid, onClick: onSecondPress, onMouseDown: onSecondPress };
}
