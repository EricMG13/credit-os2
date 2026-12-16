import { Fragment, useEffect, useId, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Missing } from "@/components/gap/Missing";
import { Skeleton } from "@/components/gap/Skeleton";
import type { PipelineNode, PipelineStage, PipelineState } from "@/components/pipeline";
import { TextLink } from "../run/TextLink";
import { useCostRolePending, useShowCosts } from "./costVisibility";
import type { ModuleStep, ModuleWord, RunFigure } from "../run/slice-activity";
import {
  getContext,
  moduleName,
  pathwayName,
  request,
  serviceText,
  type ConnectedRun,
  type Summary,
} from "./api";
import { field, label as fieldLabel } from "./layout";
import { Figure, GapNote, Well } from "./report/overview/Tile";
import { byStage } from "./report/stages";
import { asOfDate } from "./runFigures";
import { CapBandKey, CapReading, Meter } from "./runMeter";
import { ANALYST_NAME_RULE, isAnalystName } from "./start/analystName";
import { comparisonHistoryLine } from "./start/plain";
import { errorText } from "./useResource";

export type RunWithResume = ConnectedRun & {
  resumable?: boolean;
  active_resume?: string;
  resumed_from?: string;
  retained_modules?: string[];
};

type ResumePreview = {
  run_id: string;
  issuer_id: string;
  issuer_name: string;
  as_of: string;
  pathway: string;
  model: string;
  effort: string;
  status: string;
  reason: string;
  accepted_modules: string[];
  remaining_modules: string[];
  ordered_modules: string[];
  // The five figures below are sent to an Admin (and with sign-in off) only.
  cap?: string;
  cap_ceiling?: string;
  previous_cap?: string;
  hold?: string;
  estimated_remaining?: string | null;
  estimate_note: string;
  previous_spent?: string | null;
  previous_unsettled?: string | null;
  prior: { id: string; as_of: string; pathway: string } | null;
  prior_history?: Summary["prior_history"];
  overflow_count?: Summary["overflow_count"];
  prior_choice: string;
  web_lookup: boolean;
  web_search: boolean;
  actor_locked: boolean;
  submitted_by: string;
  digest: string;
};

export type ResumeAccepted = {
  run: string;
  status: string;
  resumed_from: string;
  retained_modules: string[];
  cap: string;
};

function getResumePreview(id: string, signal?: AbortSignal): Promise<ResumePreview> {
  return request<ResumePreview>(`/api/runs/${encodeURIComponent(id)}/resume`, { signal });
}

function approveResume(
  id: string,
  body: { approved: true; digest: string; submitted_by?: string },
  shownCap: string | undefined,
): Promise<ResumeAccepted> {
  return request<ResumeAccepted>(`/api/runs/${encodeURIComponent(id)}/resume`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(shownCap === undefined ? {} : { "X-Shown-Cap": shownCap }),
    },
    body: JSON.stringify(body),
  });
}

function isSignInOn() {
  return (
    typeof document !== "undefined" &&
    document.querySelector('meta[name="credit-os-sign-in"]')?.getAttribute("content") === "on"
  );
}

/**
 * Whether the current session may prepare/resume runs. When sign-in is off, preparation is
 * allowed immediately with zero extra network calls; when sign-in is on, it defaults to false
 * (fail-closed) until `/connected/context` confirms `runAccess.can_prepare`.
 */
export function useCanPrepare(): boolean {
  const signInOn = isSignInOn();
  const [canPrepare, setCanPrepare] = useState(() => !signInOn);
  useEffect(() => {
    if (!signInOn) return;
    const controller = new AbortController();
    getContext(controller.signal, true)
      .then((ctx) => {
        if (!controller.signal.aborted) setCanPrepare(Boolean(ctx.runAccess?.can_prepare));
      })
      .catch(() => {
        // Fail-closed: keep preparation actions hidden when sign-in permissions cannot be verified.
        if (!controller.signal.aborted) setCanPrepare(false);
      });
    return () => {
      controller.abort();
    };
  }, [signInOn]);
  return signInOn ? canPrepare : true;
}

function formatUsd(raw: string): string {
  const trimmed = raw.trim();
  if (/^\d+$/.test(trimmed)) return `${trimmed}.00`;
  if (/^\d+\.\d$/.test(trimmed)) return `${trimmed}0`;
  return trimmed;
}

/** Quiet provenance notice on a run resumed from an earlier stopped run. */
export function ResumedNotice({
  resumedFrom,
  retainedModules,
  pathway,
}: {
  resumedFrom: string;
  retainedModules: readonly string[];
  pathway: string;
}) {
  const count = retainedModules.length;
  return (
    <Well className="flex flex-col gap-2 border border-border-hairline px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <p className="max-w-prose text-small text-text-secondary">
          {count > 0
            ? `This run resumed from an earlier stopped run, carrying over ${String(count)} accepted ${count === 1 ? "module" : "modules"} without re-running or re-paying for ${count === 1 ? "it" : "them"}.`
            : "This run resumed from an earlier stopped run without re-running or re-paying for already-accepted modules."}
        </p>
        <TextLink
          href={`/run/${encodeURIComponent(resumedFrom)}`}
          className="min-h-8 items-center max-[480px]:min-h-11"
        >
          View earlier stopped run
        </TextLink>
      </div>
      {count > 0 && (
        <ul aria-label="Carried-over modules" className="flex flex-wrap gap-1.5">
          {retainedModules.map((code) => (
            <li key={code}>
              <Badge size="md" color="gray">
                {moduleName(code, pathway)}
              </Badge>
            </li>
          ))}
        </ul>
      )}
    </Well>
  );
}

function BudgetStat({
  term,
  value,
  emptyLabel = "Unavailable",
  note,
  emphasis = false,
}: {
  term: string;
  value: string | null;
  emptyLabel?: string;
  note?: string;
  emphasis?: boolean;
}) {
  return (
    <Well
      className={
        emphasis
          ? "flex flex-col gap-1 border border-brand-200 bg-brand-50 p-3"
          : "flex flex-col gap-1 border border-border-hairline p-3"
      }
    >
      <p
        className={emphasis ? "text-caption text-text-primary" : "text-caption text-text-tertiary"}
      >
        {term}
      </p>
      {value !== null ? (
        <Figure className="text-h4 font-medium">{value}</Figure>
      ) : (
        <p className="text-small font-medium text-text-secondary">{emptyLabel}</p>
      )}
      {note && <p className="text-caption text-text-tertiary">{note}</p>}
    </Well>
  );
}

function ModuleBreakdownPanel({
  title,
  modules,
  pathway,
  tone,
  emptyText,
}: {
  title: string;
  modules: readonly string[];
  pathway: string;
  tone: "gray" | "brand";
  emptyText: string;
}) {
  return (
    <Well className="flex flex-col gap-2 border border-border-hairline p-3">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-small font-medium text-text-primary">{title}</h3>
        <Figure className="text-caption text-text-tertiary">{String(modules.length)}</Figure>
      </div>
      {modules.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {modules.map((code) => (
            <li key={code}>
              <Badge size="md" color={tone}>
                {moduleName(code, pathway)}
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-small text-text-secondary">{emptyText}</p>
      )}
    </Well>
  );
}

function ResumeModalBody({
  runId,
  pathway,
  titleId,
  submitting,
  setSubmitting,
  onClose,
  onApproved,
}: {
  runId: string;
  pathway: string;
  titleId: string;
  submitting: boolean;
  setSubmitting: (submitting: boolean) => void;
  onClose: () => void;
  onApproved: (accepted: ResumeAccepted) => void;
}) {
  const nameErrorId = useId();
  const [plan, setPlan] = useState<ResumePreview>();
  const showCosts = useShowCosts();
  const rolePending = useCostRolePending();
  const [previewError, setPreviewError] = useState<string>();
  const [submitError, setSubmitError] = useState<string>();
  const [approved, setApproved] = useState(false);
  const [submittedBy, setSubmittedBy] = useState("");
  const [nameTouched, setNameTouched] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getResumePreview(runId, controller.signal)
      .then((preview) => {
        if (controller.signal.aborted) return;
        setPlan(preview);
        setSubmittedBy(preview.submitted_by);
      })
      .catch((failure: unknown) => {
        if (controller.signal.aborted) return;
        setPreviewError(errorText(failure) || "Could not load the resume plan.");
      });
    return () => {
      controller.abort();
    };
  }, [runId]);

  if (previewError) {
    return (
      <div className="flex flex-col gap-5 p-6">
        <h2 id={titleId} className="font-display text-h3 font-medium text-text-primary">
          Resume stopped run
        </h2>
        <Alert tone="error" title="This run cannot be resumed">
          <span className="wrap-anywhere">{serviceText(previewError, pathway)}</span>
        </Alert>
        <div className="flex flex-wrap items-center justify-end gap-3">
          <Button
            color="secondary"
            href={`/start?from=${encodeURIComponent(runId)}`}
            className="max-md:min-h-11"
          >
            Start new run from these files
          </Button>
          <Button type="button" color="secondary" onPress={onClose} className="max-md:min-h-11">
            Close
          </Button>
        </div>
      </div>
    );
  }

  if (!plan) {
    return (
      <div className="flex flex-col gap-5 p-6">
        <div className="flex flex-col gap-1">
          <h2 id={titleId} className="font-display text-h3 font-medium text-text-primary">
            Resume stopped run
          </h2>
          <p className="text-small text-text-secondary">
            Checking accepted modules and calculating the remaining budget…
          </p>
        </div>
        <Skeleton lines={4} />
        <div className="flex justify-end">
          <Button type="button" color="secondary" onPress={onClose} className="max-md:min-h-11">
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  const trimmedName = submittedBy.trim();
  const nameValid = plan.actor_locked || isAnalystName(trimmedName);
  const showNameError = !plan.actor_locked && (nameTouched || trimmedName !== "") && !nameValid;
  const canSubmit = approved && nameValid && !rolePending;
  // An Admin (or sign-in off) approves a cap the page shows; any other account approves the
  // summary without a figure and the service binds the cap itself.
  const shownCap = showCosts ? plan.cap : undefined;
  const formattedCap = shownCap === undefined ? undefined : formatUsd(shownCap);
  const historyLine = comparisonHistoryLine(plan);
  const unsettled =
    showCosts && plan.previous_unsettled && Number(plan.previous_unsettled) > 0
      ? `Includes USD ${formatUsd(plan.previous_unsettled)} unsettled or unknown`
      : undefined;

  async function handleApprove() {
    if (!plan || !canSubmit || submitting) return;
    if (showCosts && shownCap === undefined) {
      setSubmitError("The resume summary did not state its spending cap. Reload and try again.");
      return;
    }
    setSubmitting(true);
    setSubmitError(undefined);
    const body: { approved: true; digest: string; submitted_by?: string } = plan.actor_locked
      ? { approved: true, digest: plan.digest }
      : { approved: true, digest: plan.digest, submitted_by: trimmedName };
    try {
      const accepted = await approveResume(runId, body, shownCap);
      setSubmitting(false);
      onApproved(accepted);
    } catch (failure: unknown) {
      setSubmitting(false);
      setSubmitError(errorText(failure) || "Could not resume this run.");
    }
  }

  return (
    <div className="flex flex-col gap-5 p-6">
      <div className="flex flex-col gap-2 border-b border-border-hairline pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id={titleId} className="font-display text-h3 font-medium text-text-primary">
            Resume stopped run
          </h2>
          <Badge color="brand">{pathwayName(plan.pathway)}</Badge>
        </div>
        <p className="text-small text-text-secondary">
          <span className="font-medium text-text-primary">{plan.issuer_name}</span>
          {plan.as_of ? ` · As of ${asOfDate(plan.as_of)}` : ""}
          {" · Same source files — already-accepted modules are skipped without re-paying."}
        </p>
        {historyLine && <p className="text-small text-text-secondary">{historyLine}</p>}
        <p className="text-caption text-text-tertiary">
          Need to change files or settings?{" "}
          <TextLink
            href={`/start?from=${encodeURIComponent(runId)}`}
            className="min-h-8 items-center max-[480px]:min-h-11"
          >
            Start new run from these files
          </TextLink>
        </p>
      </div>

      {formattedCap !== undefined && plan.hold !== undefined && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <BudgetStat term="Fresh spending cap" value={`USD ${formattedCap}`} emphasis />
          <BudgetStat term="Single-call hold" value={`USD ${formatUsd(plan.hold)}`} />
          <BudgetStat
            term="Estimated remaining"
            value={
              typeof plan.estimated_remaining === "string"
                ? `USD ${formatUsd(plan.estimated_remaining)}`
                : null
            }
            emptyLabel="Not measured"
            note={plan.estimate_note ? serviceText(plan.estimate_note, plan.pathway) : undefined}
          />
          <BudgetStat
            term="Previous run spent"
            value={
              typeof plan.previous_spent === "string"
                ? `USD ${formatUsd(plan.previous_spent)}`
                : null
            }
            emptyLabel="Unavailable"
            note={typeof plan.previous_spent === "string" ? unsettled : undefined}
          />
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <ModuleBreakdownPanel
          title={showCosts ? "Skipped (already accepted, USD 0.00)" : "Skipped (already accepted)"}
          modules={plan.accepted_modules}
          pathway={plan.pathway}
          tone="gray"
          emptyText="No modules were accepted in the previous run."
        />
        <ModuleBreakdownPanel
          title="Remaining to run"
          modules={plan.remaining_modules}
          pathway={plan.pathway}
          tone="brand"
          emptyText="All analytical modules are already accepted. Resuming will only assemble and publish the report."
        />
      </div>

      <div className="flex flex-col gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle p-4">
        {plan.actor_locked ? (
          <p className="text-small text-text-secondary">
            Approving as <span className="font-medium text-text-primary">{plan.submitted_by}</span>
          </p>
        ) : (
          <div className="flex flex-col gap-1">
            <label className={fieldLabel}>
              Your name
              <input
                type="text"
                className={field}
                value={submittedBy}
                disabled={submitting}
                aria-invalid={showNameError ? "true" : undefined}
                aria-describedby={showNameError ? nameErrorId : undefined}
                onChange={(event) => {
                  setSubmittedBy(event.target.value);
                }}
                onBlur={() => {
                  setNameTouched(true);
                }}
              />
            </label>
            {showNameError && (
              <p id={nameErrorId} role="alert" className="text-small text-error-primary">
                {ANALYST_NAME_RULE}
              </p>
            )}
          </div>
        )}

        <label className="flex min-h-8 items-start gap-2.5 text-small font-medium text-text-primary max-[480px]:min-h-11">
          <input
            type="checkbox"
            className="mt-1 size-4 shrink-0"
            checked={approved}
            disabled={submitting}
            onChange={(event) => {
              setApproved(event.target.checked);
            }}
          />
          <span>
            {formattedCap === undefined
              ? "I approve resuming this run on the same source files (already-accepted modules will be skipped without re-paying)."
              : `I approve resuming this run on the same source files with a fresh spending cap of USD ${formattedCap} (already-accepted modules will be skipped without re-paying).`}
          </span>
        </label>
      </div>

      {submitError && (
        <Alert tone="error" title="Could not resume run">
          <span className="wrap-anywhere">{serviceText(submitError, plan.pathway)}</span>
        </Alert>
      )}

      {rolePending && (
        <p role="status" className="text-small text-text-secondary">
          Checking your account before this run can be approved…
        </p>
      )}
      <div className="flex flex-wrap items-center justify-end gap-3">
        <Button
          type="button"
          color="secondary"
          isDisabled={submitting}
          onPress={onClose}
          className="max-md:min-h-11"
        >
          Cancel
        </Button>
        <Button
          type="button"
          isDisabled={!canSubmit || submitting}
          onPress={() => {
            void handleApprove();
          }}
          className="max-md:min-h-11"
        >
          {submitting ? "Submitting…" : "Approve and resume run"}
        </Button>
      </div>
    </div>
  );
}

/** Preview and explicit analyst approval modal for resuming a stopped run on the same files. */
export function ResumeApprovalModal({
  open,
  runId,
  pathway,
  onClose,
  onApproved,
}: {
  open: boolean;
  runId: string;
  pathway: string;
  onClose: () => void;
  onApproved: (accepted: ResumeAccepted) => void;
}) {
  const titleId = useId();
  const [submitting, setSubmitting] = useState(false);

  return (
    <ModalOverlay
      isOpen={open}
      isDismissable={!submitting}
      onOpenChange={(next) => {
        if (!next && !submitting) onClose();
      }}
    >
      <Modal className="sm:max-w-3xl">
        <Dialog aria-labelledby={titleId}>
          {open && (
            <ResumeModalBody
              runId={runId}
              pathway={pathway}
              titleId={titleId}
              submitting={submitting}
              setSubmitting={setSubmitting}
              onClose={() => {
                setSubmitting(false);
                onClose();
              }}
              onApproved={(accepted) => {
                setSubmitting(false);
                onApproved(accepted);
              }}
            />
          )}
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

const REPORT = "Report";

type PipelineAssessment = NonNullable<ConnectedRun["module_outputs"]>[number];

const STATE: Record<ModuleWord, PipelineState> = {
  Finished: "delivered",
  Running: "running",
  Queued: "queued",
  "Not run": "queued",
  "Not assessable": "blocked",
  Interrupted: "failed",
};

function resolvedNodeStatus(
  code: string,
  step: ModuleStep,
  output: PipelineAssessment | undefined,
  retained: ReadonlySet<string>,
): { state: PipelineState; word: string; resumed: boolean } {
  const assessment = output?.assessment;
  const terminal = step.state === "Finished" || step.state === "Not assessable";
  const resumed =
    code !== "Report" &&
    terminal &&
    (output?.provenance === "retained-response" ||
      (retained.has(code) && output?.provenance !== "new-response"));
  if (step.state === "Finished") {
    if (assessment === "not-assessable") {
      return { state: "blocked", word: "Not assessable", resumed };
    }
    if (assessment === "delivered-with-gaps") {
      return { state: "delivered", word: "Delivered with gaps", resumed };
    }
    if (assessment === "readable") {
      return { state: "delivered", word: "Delivered", resumed };
    }
  }
  return { state: STATE[step.state], word: step.state, resumed };
}

/**
 * The run's modules as the five stages the report uses, then the report's own delivery as a last
 * stage. `modules` and `steps` are the same list (the run's own order), one row each.
 */
export function pipelineStages(
  modules: readonly (readonly [string, string])[],
  steps: readonly ModuleStep[],
  moduleOutputs?: ConnectedRun["module_outputs"],
  retainedModules?: readonly string[],
): PipelineStage[] {
  const byCode = new Map((moduleOutputs ?? []).map((output) => [output.module, output]));
  const retained = new Set(retainedModules ?? []);
  const nodes: (PipelineNode & { report: boolean })[] = steps.flatMap((step, index) => {
    const code = modules[index]?.[0];
    if (step.kind !== "module" || code === undefined) return [];
    const resolved = resolvedNodeStatus(code, step, byCode.get(code), retained);
    return [
      {
        id: code,
        name: step.name,
        state: resolved.state,
        word: resolved.word,
        ...(resolved.resumed ? { resumed: true } : {}),
        ...(step.detail === null ? {} : { detail: step.detail }),
        report: code === REPORT,
      },
    ];
  });
  const analytical = nodes.filter((node) => !node.report);
  const stages = byStage(analytical).map(({ name, rows }) => ({ name, nodes: rows }));
  const delivery = nodes.filter((node) => node.report);
  return delivery.length > 0 ? [...stages, { name: "Report delivery", nodes: delivery }] : stages;
}

/** Where the run stopped, as the record marks it: the module the checks stopped it at (alone, the
 * others in flight being bystanders) or, for a run that was lost, the modules it was running. */
export function stoppedAt(
  steps: readonly ModuleStep[],
  checkerStop: boolean,
): {
  names: string[];
  detail: string | null;
} {
  const modules = steps.filter((step) => step.kind === "module");
  const refused = modules.find((step) => step.detail !== null);
  if (refused) return { names: [refused.name], detail: refused.detail };
  if (checkerStop) return { names: [], detail: null };
  return {
    names: modules.filter((step) => step.state === "Interrupted").map((step) => step.name),
    detail: null,
  };
}

/** The header band of the pipeline tile: spend first in reading order, beside the title from lg up. */
export const HEADER_GRID = "grid gap-2 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start";
export const HEADER_BLOCK = "grid min-w-0 gap-2 lg:col-start-1 lg:row-start-1";
export const SPEND_BLOCK = "min-w-0 lg:col-start-2 lg:row-start-1";

type SpendParts = { cap: string | null; settled: string | null; held: string | null };

/**
 * Spend against the cap: the amount "of" the cap, one meter, then settled and reserved as two
 * items. The full sentence is the meter's text for assistive technology only.
 */
export function SpendBlock({
  spend,
  parts,
  label = "Spend",
}: {
  spend: RunFigure;
  parts: SpendParts;
  label?: string;
}) {
  const metered = spend.value !== null && spend.bar !== null;
  return (
    <section aria-label={label} className={SPEND_BLOCK}>
      <Well className="flex flex-col gap-2 p-3">
        <p className="text-caption text-text-tertiary">Spend against the cap</p>
        {spend.value !== null && (
          <p className="flex flex-wrap items-baseline gap-x-2 text-small text-text-secondary">
            <Figure className="text-h3 font-medium">{spend.value}</Figure>
            {metered && parts.cap !== null && (
              <span>
                of <Figure className="text-text-secondary">{parts.cap}</Figure>
              </span>
            )}
          </p>
        )}
        {spend.value === null ? (
          <GapNote>{spend.bar === null ? spend.note : "Spend is not known"}</GapNote>
        ) : spend.bar === null ? (
          <span className="text-small text-text-tertiary">{spend.note}</span>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <Meter
                value={spend.bar.value}
                max={spend.bar.max}
                name="Spend against cap"
                valueText={spend.bar.label}
                limit
              />
              <CapReading value={spend.bar.value} max={spend.bar.max} />
            </div>
            <CapBandKey />
            {parts.settled !== null && parts.held !== null && (
              <dl className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-text-secondary">
                {[
                  ["Settled", parts.settled],
                  ["Reserved or unknown", parts.held],
                ].map(([term, value]) => (
                  <div key={term} className="flex items-baseline gap-1.5">
                    <dt>{term}</dt>
                    <dd>
                      <Figure className="text-caption">{value}</Figure>
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </>
        )}
      </Well>
    </section>
  );
}

/** How long the run has been going, as its record states it: numerals in mono, units in text. */
export function ElapsedLine({ elapsed }: { elapsed: { value: string | null; note: string } }) {
  return (
    <p className="flex flex-wrap items-baseline gap-x-3 text-small text-text-secondary">
      <span>Elapsed</span>
      <span className="font-medium text-text-primary">
        {elapsed.value === null ? (
          <Missing />
        ) : (
          elapsed.value.split(" ").map((token, index) => (
            <Fragment key={index}>
              {index > 0 && " "}
              {/^\d+$/.test(token) ? <Figure>{token}</Figure> : token}
            </Fragment>
          ))
        )}
      </span>
      <span className="text-text-tertiary">{elapsed.note}</span>
    </p>
  );
}
