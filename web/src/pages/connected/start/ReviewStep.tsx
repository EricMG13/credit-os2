import { Badge } from "@/components/base/badges/badges";
import { SubmitConfirmation } from "../../run/start/Start";
import { drawnModules, pathwayName } from "../api";
import { ErrorNotice, heading } from "../layout";
import { decided, groupLimits } from "./limits";
import { moduleNames } from "./limitWords";
import { ReviewSheet } from "./ReviewSheet";
import { type IntakeEditTarget, SYNTHETIC_LIMITS, type Review } from "./intake";
import { HEADING_FOCUS, focusStep } from "./fields";

/** Beside the unverified-pair sentence, the review-only line is its action alone (the reason is said once). */
const PREFLIGHT_ACTION =
  "Ask the person running Credit OS to start the service with --copilot-preflight.";

function ReviewApproval({
  blocker,
  approved,
  disabled,
  onApprove,
}: {
  blocker: string;
  approved: boolean;
  disabled: boolean;
  onApprove: (approved: boolean) => void;
}) {
  return (
    <>
      {blocker && (
        <p id="run-submit-blocker" className="text-small text-text-secondary">
          {blocker}
        </p>
      )}
      <label className="flex min-h-8 items-center gap-2 text-small font-medium text-text-primary max-[480px]:min-h-11">
        <input
          className="size-4 shrink-0"
          type="checkbox"
          aria-describedby={blocker ? "run-submit-blocker" : undefined}
          checked={approved}
          disabled={disabled}
          onChange={(event) => {
            onApprove(event.target.checked);
          }}
        />
        Approve: I have read this summary and want this run started
      </label>
    </>
  );
}

function ReviewNotes({ synthetic, idNote }: { synthetic: boolean; idNote: string }) {
  return (
    <>
      {synthetic && (
        // Its own heading: these are the test's rules, not a statement about what leaves.
        <section aria-label="About this test" className="grid min-w-0 gap-2">
          <h3 className="text-small font-medium text-text-primary">About this test</h3>
          <p className="text-small text-text-secondary">{SYNTHETIC_LIMITS}</p>
        </section>
      )}
      {idNote && <p className="text-small text-text-secondary">{idNote}</p>}
    </>
  );
}

/**
 * What is being started, restated where it is confirmed. Every row is a fact the review already
 * shows: the reviewed answers, the summary's documents, modules and limits.
 */
function confirmationFacts(review: Review): readonly (readonly [string, string])[] {
  const { run, identity } = review.answers.context;
  const { groups } = groupLimits(review.summary.items);
  const refusing = moduleNames(
    review.summary.items.filter((item) => item.outcome === "will_refuse"),
  );
  return [
    ["Issuer", identity.issuer_name],
    ["As of", run.as_of],
    ["Pathway", pathwayName(run.pathway)],
    ["Documents read", String(review.summary.documents.length)],
    ["Modules", String(drawnModules(review.summary.modules).length)],
    ["Limits accepted", groups.length ? String(groups.length) : "No limits found"],
    ...(refusing.length ? ([["Will refuse", refusing.join(", ")]] as const) : []),
    ["Submitted by", review.answers.submitted_by],
  ];
}

/** Whether Submit spends: the mode, said once at the top of the decision. */
function ModeChip({ synthetic }: { synthetic: boolean }) {
  return (
    <Badge size="md" color={synthetic ? "brand" : "warning"} className="shrink-0">
      {synthetic ? "No-cost test" : "Paid run"}
    </Badge>
  );
}

function ReviewSubmit({
  blocker,
  reviewOnly,
  modelVerified,
  synthetic,
  checksComplete,
  approved,
  busy,
  ready,
  error,
  submitUncertain,
  onSubmit,
  facts,
}: Pick<
  Parameters<typeof ReviewConfirmation>[0],
  | "synthetic"
  | "reviewOnly"
  | "modelVerified"
  | "checksComplete"
  | "approved"
  | "busy"
  | "ready"
  | "error"
  | "submitUncertain"
  | "onSubmit"
> & { blocker: string; facts: readonly (readonly [string, string])[] }) {
  const submitLabel = busy === "submit" ? "Submitting…" : "Submit run";
  const confirmation = confirmationFor(synthetic, submitUncertain);
  const submitDisabled =
    !checksComplete || !approved || busy !== undefined || (!synthetic && !modelVerified);
  return (
    <>
      <p className="text-caption text-text-tertiary tabular-nums xl:hidden">{ready}</p>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-3">
        <p id="run-submit-cost" className="min-w-48 flex-1 text-small text-text-secondary">
          <SubmissionCost
            synthetic={synthetic}
            disabled={submitDisabled}
            modelVerified={modelVerified}
          />
          {!synthetic && !modelVerified && (
            <span className="mt-2 block">
              {reviewOnly
                ? PREFLIGHT_ACTION
                : "Paid Submit needs a verified model and effort. Choose a verified pair in Advanced and review the run again. Refreshing or leaving Start a run discards your browser draft."}
            </span>
          )}
        </p>
        <SubmitConfirmation
          className="w-full shrink-0 sm:w-auto"
          label={submitLabel}
          confirm={confirmation}
          isDisabled={submitDisabled}
          describedBy={blocker ? "run-submit-cost run-submit-blocker" : "run-submit-cost"}
          noCost={synthetic}
          facts={facts}
          onConfirm={onSubmit}
        />
      </div>
    </>
  );
}

export function ReviewConfirmation({
  modelVerified,
  reviewOnly = false,
  review,
  accepted,
  approved,
  checksComplete,
  busy,
  error,
  submitUncertain,
  synthetic,
  ready,
  idNote,
  onAccept,
  onApprove,
  onEdit,
  onModules,
  onSubmit,
}: {
  modelVerified: boolean;
  reviewOnly?: boolean;
  idNote: string;
  review: Review;
  accepted: Set<string>;
  approved: boolean;
  checksComplete: boolean;
  busy?: "review" | "submit" | "documents" | "copy";
  error: string;
  submitUncertain: boolean;
  synthetic: boolean;
  ready: string;
  onAccept: (ids: readonly string[], checked: boolean) => void;
  onApprove: (approved: boolean) => void;
  onEdit: (step: IntakeEditTarget) => void;
  onModules: (modules: string[]) => void;
  onSubmit: () => void;
}) {
  const locked = busy !== undefined || submitUncertain;
  const { groups } = groupLimits(review.summary.items);
  const undecided = groups.filter((group) => !decided(group, accepted)).length;
  const walkthroughBlocker = synthetic && review.summary.synthetic_blocker;
  const blocker = walkthroughBlocker
    ? `Review only. ${walkthroughBlocker}`
    : submitBlocker(undecided, approved);
  // An unverified paid run explains itself beside Submit; the approval blocker shows otherwise.
  const shownBlocker = undecided || synthetic || modelVerified ? blocker : "";
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <ReviewSheet
        review={review}
        accepted={accepted}
        disabled={locked}
        onEdit={onEdit}
        onModules={onModules}
        onAccept={onAccept}
        synthetic={synthetic}
        decision={{
          head: (
            <h2 ref={focusStep} tabIndex={-1} className={`${heading} ${HEADING_FOCUS}`}>
              Review and start
            </h2>
          ),
          mode: <ModeChip synthetic={synthetic} />,
          notes: <ReviewNotes synthetic={synthetic} idNote={idNote} />,
          submit: (
            <div className="grid gap-3">
              <ReviewApproval
                blocker={shownBlocker}
                approved={approved}
                disabled={!!walkthroughBlocker || !checksComplete || locked}
                onApprove={onApprove}
              />
              <ReviewSubmit
                blocker={shownBlocker}
                reviewOnly={reviewOnly}
                modelVerified={modelVerified}
                synthetic={synthetic}
                checksComplete={checksComplete && !walkthroughBlocker}
                approved={approved}
                busy={busy}
                error={error}
                submitUncertain={submitUncertain}
                ready={ready}
                facts={confirmationFacts(review)}
                onSubmit={onSubmit}
              />
            </div>
          ),
        }}
      />
    </div>
  );
}

function submitBlocker(undecided: number, approved: boolean) {
  if (undecided > 0)
    return `${String(undecided)} ${undecided === 1 ? "decision" : "decisions"} left before you can approve.`;
  return approved ? "" : "Approve the summary before submitting.";
}

const PAID_RUN_LIMIT = "If the run reaches its limit, the service stops it.";

/**
 * The sentence beside Submit: while Submit is disabled it never promises a confirmation, and for
 * an unverified model and effort it says that is why (E-ST-05).
 */
function SubmissionCost({
  synthetic,
  disabled,
  modelVerified,
}: {
  synthetic: boolean;
  disabled: boolean;
  modelVerified: boolean;
}) {
  const opens = disabled ? "" : "Submit opens a confirmation. ";
  if (synthetic)
    return <>{opens}The test uses the supplied documents and makes no paid provider calls.</>;
  return modelVerified ? (
    <>
      {opens}
      {PAID_RUN_LIMIT}
    </>
  ) : (
    <>Submit is unavailable: this model and effort are not verified for this service.</>
  );
}

function confirmationFor(synthetic: boolean, submitUncertain: boolean) {
  if (submitUncertain) {
    const mode = synthetic
      ? "This test makes no paid provider calls."
      : "This is a paid run and the run limit still applies.";
    return {
      title: synthetic ? "Retry the no-cost test?" : "Retry the paid submission?",
      text: `Your first submission may have started the run. Confirm to send the same approved draft again. If a run already exists, the service returns it. ${mode}`,
      action: synthetic ? "Retry no-cost test" : "Retry paid submission",
    };
  }
  if (synthetic)
    return {
      title: "Start a no-cost test?",
      text: "This test runs the workflow with the supplied documents and makes no paid provider calls.",
      action: "Start no-cost test",
    };
  return {
    title: "Start a paid run?",
    text: `${PAID_RUN_LIMIT} Once it starts, what it has spent cannot be taken back.`,
    action: "Start run",
  };
}
