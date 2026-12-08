import { Badge } from "@/components/base/badges/badges";
import { SubmitConfirmation } from "../../run/start/Start";
import { drawnModules, pathwayName } from "../api";
import { Figure } from "../report/overview/Tile";
import { ErrorNotice, heading } from "../layout";
import { decided, groupLimits } from "./limits";
import { moduleNames } from "./limitWords";
import { ReviewSheet } from "./ReviewSheet";
import { type FormStep, SYNTHETIC_LIMITS, type Review } from "./intake";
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
 * shows: the reviewed answers, the summary's documents, modules and limits, and the cost or cap.
 */
function confirmationFacts(
  review: Review,
  synthetic: boolean,
  capText: string | null,
  showCosts: boolean,
): readonly (readonly [string, string])[] {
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
    ...(synthetic
      ? ([["Cost", "USD 0.00 · No-cost test"]] as const)
      : showCosts
        ? ([["Cap", capText ?? "Unavailable"]] as const)
        : []),
  ];
}

/** The cap as the tile's largest figure, in mono, with what it caps. */
function CostLead({
  synthetic,
  capText,
  pathway,
}: {
  synthetic: boolean;
  capText: string | null;
  pathway: string;
}) {
  const figure = synthetic
    ? {
        caption: "What it will cost",
        amount: "USD 0.00",
        note: capText ? `A paid run is capped at ${capText}` : undefined,
      }
    : {
        caption: "Per-run spending cap",
        amount: capText ?? "Unavailable",
        note: pathwayName(pathway),
      };
  return (
    <>
      <p className="text-caption text-text-tertiary">{figure.caption}</p>
      <Figure className={capText || synthetic ? "text-metric font-medium" : "text-h4"}>
        {figure.amount}
      </Figure>
      {figure.note && <p className="text-small text-text-secondary">{figure.note}</p>}
    </>
  );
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
  capText,
  capAvailable,
  showCosts = true,
  ready,
  error,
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
  | "capText"
  | "capAvailable"
  | "showCosts"
  | "ready"
  | "error"
  | "onSubmit"
> & { blocker: string; facts: readonly (readonly [string, string])[] }) {
  const submitLabel = submitLabelFor({ busy, synthetic, capText, showCosts });
  const confirmation = confirmationFor(synthetic, capText, showCosts);
  const submitDisabled =
    !checksComplete ||
    !approved ||
    busy !== undefined ||
    (!synthetic && (!capAvailable || !modelVerified));
  return (
    <>
      <p className="text-caption text-text-tertiary tabular-nums xl:hidden">{ready}</p>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-3">
        <p id="run-submit-cost" className="min-w-48 flex-1 text-small text-text-secondary">
          <SubmissionCost
            synthetic={synthetic}
            capText={capText}
            showCosts={showCosts}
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
  capText,
  capAvailable,
  showCosts = true,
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
  capText: string | null;
  capAvailable: boolean;
  /** False for an account that may not see costs: no cap is drawn, said or sent. */
  showCosts?: boolean;
  synthetic: boolean;
  ready: string;
  onAccept: (ids: readonly string[], checked: boolean) => void;
  onApprove: (approved: boolean) => void;
  onEdit: (step: FormStep) => void;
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
          cost:
            showCosts || synthetic ? (
              <CostLead
                synthetic={synthetic}
                capText={capText}
                pathway={review.answers.context.run.pathway}
              />
            ) : null,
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
                capText={capText}
                capAvailable={capAvailable}
                showCosts={showCosts}
                ready={ready}
                facts={confirmationFacts(review, synthetic, capText, showCosts)}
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

/**
 * The cost sentence follows Submit: while Submit is disabled it never promises a confirmation, and
 * for an unverified model and effort it says that is why (E-ST-05).
 */
function SubmissionCost({
  synthetic,
  capText,
  showCosts,
  disabled,
  modelVerified,
}: {
  synthetic: boolean;
  capText: string | null;
  showCosts: boolean;
  disabled: boolean;
  modelVerified: boolean;
}) {
  const opens = disabled ? "" : "Submit opens a confirmation. ";
  if (synthetic)
    return <>{opens}The test uses the supplied documents and makes no paid provider calls.</>;
  const unverified =
    "Submit is unavailable: this model and effort are not verified for this service.";
  if (!showCosts)
    return modelVerified ? (
      <>{opens}Once confirmed, this run starts and stops at its run limit.</>
    ) : (
      <>{unverified}</>
    );
  if (capText === null)
    return (
      <>
        The spending cap is unavailable. Reopen the form to load it before submitting.
        {!modelVerified && ` ${unverified}`}
      </>
    );
  if (!modelVerified) return <>{unverified}</>;
  return (
    <>
      {opens}Once confirmed, this run can spend up to{" "}
      <strong className="tabular-nums">{capText}</strong>.
    </>
  );
}

function submitLabelFor({
  busy,
  synthetic,
  capText,
  showCosts,
}: {
  busy?: "review" | "submit" | "documents" | "copy";
  synthetic: boolean;
  capText: string | null;
  showCosts: boolean;
}) {
  if (busy === "submit") return "Submitting…";
  if (synthetic || !showCosts) return "Submit run";
  return `Submit, spend up to ${capText ?? "the cap"}`;
}

function confirmationFor(synthetic: boolean, capText: string | null, showCosts: boolean) {
  if (synthetic)
    return {
      title: "Start a no-cost test?",
      text: "This test runs the workflow with the supplied documents and spends USD 0.00.",
      action: "Start no-cost test",
    };
  if (!showCosts)
    return {
      title: "Start a paid run?",
      text: "This run stops when it reaches its run limit. Once it starts, what it has spent cannot be taken back.",
      action: "Start run",
    };
  return {
    title: "Start a paid run?",
    text: `This run can spend up to ${capText ?? "the configured cap"} and stops when it reaches that cap. Once it starts, what it has spent cannot be taken back.`,
    action: `Start run, up to ${capText ?? "the cap"}`,
  };
}
