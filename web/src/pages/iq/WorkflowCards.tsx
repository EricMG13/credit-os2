import { useId, type ReactNode } from "react";
import { Alert } from "@/components/alert/Alert";
import type { BadgeColors } from "@/components/base/badges/badge-types";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Pipeline, type PipelineState } from "@/components/pipeline/Pipeline";
import { StatusShape } from "@/components/status/shapes";
import { nextWorkflowStep, type ViewFirstRequired } from "./apiV2";
import type * as V2 from "./apiV2";
import type { PickedSkill } from "./CommandMenus";

export type WorkflowAction =
  | { kind: "files" | "gap" | "draft" | "warn_send" | "warn_cancel" | "check" | "plan" }
  | { kind: "mode"; mode: V2.ChainMode }
  | { kind: "start"; plan: V2.ChainPlanReply }
  | { kind: "continue"; chain: V2.ChainReply; confirmStepIdx?: number }
  | { kind: "rerun"; chain: V2.ChainReply }
  | ({
      kind: "vf";
      values: Partial<Record<V2.ViewFirstPoint, string>>;
    } & Pick<ViewFirstRequired, "chainId" | "stepIdx" | "rev" | "topicKey">);

type Props = {
  busy?: boolean;
  locked?: boolean;
  deskActionsBlocked?: boolean;
  evidence?: V2.EvidenceReply | null;
  evidenceScope?: { issuer?: string; period?: string };
  plan?: V2.ChainPlanReply | null;
  chains?: readonly V2.ChainReply[];
  runDrafts?: readonly V2.RunDraftReply[];
  topicNames?: ReadonlyMap<string, string>;
  viewFirstTarget?: ViewFirstRequired | null;
  privateWarning?: {
    matchedCount: number;
    scanIncomplete: boolean;
    chain?: V2.ChainReply;
  } | null;
  workflowError?: string | null;
  ready?: { mode: V2.ChainMode; skills: readonly PickedSkill[] } | null;
  onAction: (action: WorkflowAction) => void;
};

const PIPE: Record<V2.ChainStepState, [PipelineState, string]> = {
  queued: ["queued", "Queued"],
  running: ["running", "Running"],
  needs_you: ["blocked", "Needs you"],
  blocked: ["blocked", "Blocked"],
  stopped: ["failed", "Stopped"],
  failed: ["failed", "Failed"],
  ready: ["delivered", "Ready"],
};
const VF: readonly [V2.ViewFirstPoint, string][] = [
  ["direction", "Direction"],
  ["call", "The call"],
  ["order_of_names", "Order of names"],
  ["what_would_change", "What would change the view"],
];
const ROW = "flex flex-wrap items-center gap-2";
const SUB = "text-caption text-text-small-strong";
const CTL =
  "min-h-8 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] bg-[var(--cs-surface)]";
const INP = `w-full ${CTL} px-3 py-1.5 text-small text-[var(--cs-ink)]`;
const cap = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);
const GAP_FIELDS = new Map([
  ["terms_version", "Terms version"],
  ["period", "Period"],
  ["event", "Event"],
  ["event_id", "Event"],
  ["event_date", "Event"],
  ["instrument", "Instrument"],
  ["scope", "Scope"],
]);
const GAP_REASONS = new Map([
  ["not_recorded", "is not recorded in this run."],
  ["not_recorded_in_run", "is not recorded in this run."],
  ["mismatch", "does not match this run."],
  ["event_after_run", "occurred after this run."],
  ["unreadable_date", "date could not be read."],
  ["missing", "is missing from this run."],
  ["stale", "is out of date for this run."],
]);
const humanize = (value: string) => cap(value.replaceAll("_", " "));

function gapSentence({ field, reason }: V2.EvidenceReply["gaps"][number]): string {
  const subject = GAP_FIELDS.get(field) ?? humanize(field);
  const predicate = GAP_REASONS.get(reason.endsWith("_mismatch") ? "mismatch" : reason);
  return predicate
    ? `${subject} ${predicate}`
    : `${subject} — ${humanize(reason).replace(/[.!?]$/u, "")}.`;
}

function evidenceLabel(evidence: V2.EvidenceReply): string {
  switch (evidence.outcome) {
    case "use_run":
      return "Run available";
    case "use_run_with_gap":
      return `Run available — ${String(evidence.gaps.length)} ${evidence.gaps.length === 1 ? "gap" : "gaps"}`;
    case "use_files":
      return "Files available";
    case "draft_run":
      return "Run needed";
  }
}
const PURPOSE_LABELS: Readonly<Record<string, string>> = {
  earnings_update: "Earnings update",
  new_issue: "New issue",
  event_review: "Event review",
  liquidity_check: "Liquidity check",
  covenant_review: "Covenant review",
  full: "Full assessment",
  lite: "Lite assessment",
  deep: "Deep assessment",
  credit_screening: "Credit screening",
  credit_snapshot: "Full credit assessment",
  lite_credit_assessment: "Lite credit assessment",
  deep_credit_assessment: "Deep credit assessment",
  covenant_refinancing: "Covenant & refinancing",
  distressed_restructuring: "Distressed & restructuring",
};

function purposeLabel(purpose: string): string {
  const label = Object.hasOwn(PURPOSE_LABELS, purpose) ? PURPOSE_LABELS[purpose] : undefined;
  return label ?? cap(purpose.replaceAll("_", " "));
}

function skillLabel(id: string) {
  if (id === "set-up-issuer") return "Set up issuer";
  if (id === "whats-changed") return "What's Changed";
  return id.split("-").map(cap).join(" ");
}

const TONE: Record<string, BadgeColors> = {
  ready: "success",
  running: "brand",
  failed: "error",
  stopped: "error",
};
const tone = (s: string): BadgeColors =>
  s === "queued" || s === "draft" ? "gray" : (TONE[s] ?? "warning");
const tag = (c: BadgeColors, t: string) => (
  <Badge size="sm" color={c}>
    {t}
  </Badge>
);
function isSafeStartHref(href: string): boolean {
  if ((href !== "/start" && !href.startsWith("/start?")) || href.startsWith("//")) return false;
  try {
    const u = new URL(href, window.location.origin);
    return u.origin === window.location.origin && u.pathname === "/start";
  } catch {
    console.warn("Invalid start run deep link");
    return false;
  }
}
const Card = ({ t, r, children }: { t: string; r?: ReactNode; children: ReactNode }) => (
  <section aria-label={t} className="cs-ops-card flex flex-col gap-3">
    <div className={`${ROW} justify-between`}>
      <h2 className="text-small font-semibold text-[var(--cs-ink)]">{t}</h2>
      {r && <div className={ROW}>{r}</div>}
    </div>
    {children}
  </section>
);
function topicFallback(key: string): string {
  if (!key) return "";
  if (key.startsWith("watchlist:")) return "Selected watchlist";
  if (key.startsWith("run:")) return "Selected run";
  if (key.startsWith("file:")) return "Selected file";
  if (key.startsWith("id:")) return "Selected issuer";
  return /^(?:name|industry|sector):(.+)$/u.exec(key)?.[1] ?? "Selected topic";
}

function stepName(
  s: V2.ChainPlanReply["steps"][number] | V2.ChainReply["steps"][number],
  topicNames: ReadonlyMap<string, string>,
) {
  const skill = skillLabel(s.skillId);
  const topicKey = s.topicKey ?? "";
  const topic = s.topicLabel || topicNames.get(topicKey) || topicFallback(topicKey);
  return topic ? `${skill} · ${topic}` : skill;
}

function ChainProgress({
  steps,
  topicNames,
}: {
  steps: V2.ChainReply["steps"];
  topicNames: ReadonlyMap<string, string>;
}) {
  return (
    <ol aria-label="Chain progress" className="grid gap-2 border-s border-connector ps-3">
      {steps.map((step) => (
        <li
          key={step.idx}
          data-node={PIPE[step.state][0]}
          className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 rounded-lg border border-border-subtle bg-surface-subtle px-2.5 py-2 text-small"
        >
          <span className="min-w-0 flex-1 wrap-anywhere">{stepName(step, topicNames)}</span>
          <Badge
            size="sm"
            color={tone(step.state)}
            className="gap-1"
            icon={step.state === "stopped" ? <StatusShape shape="square" /> : undefined}
          >
            {PIPE[step.state][1]}
          </Badge>
        </li>
      ))}
    </ol>
  );
}

export function WorkflowCards(p: Props) {
  const modeId = useId();
  const { busy = false, locked = false, evidence: ev = null, plan = null, chains = [] } = p;
  const { runDrafts: rds = [], viewFirstTarget: vf = null, privateWarning: warn = null } = p;
  const { workflowError: err = null } = p;
  const r = p.ready ?? null;
  if (!ev && !plan && !chains.length && !rds.length && !vf && !warn && !err && !r) return null;
  const topicNames = new Map(p.topicNames);
  for (const draft of rds) {
    if (draft.issuerKey && !topicNames.has(draft.issuerKey))
      topicNames.set(draft.issuerKey, draft.issuerName);
  }
  const wfDis = busy || locked || p.deskActionsBlocked;
  const evC: BadgeColors =
    ev?.outcome === "use_run" ? "success" : ev?.outcome === "use_run_with_gap" ? "warning" : "gray";
  const btn = (l: string, a: WorkflowAction, sec = false, dis = false) => {
    const isWarn = a.kind === "warn_send" || a.kind === "warn_cancel";
    return (
      <Button
        size="sm"
        color={sec ? "secondary" : "primary"}
        isDisabled={
          (isWarn
            ? busy || (a.kind === "warn_send" && warn?.chain !== undefined && p.deskActionsBlocked)
            : wfDis) || dis
        }
        onPress={() => {
          p.onAction(a);
        }}
      >
        {l}
      </Button>
    );
  };
  const draftBtn = btn("Draft a new run", { kind: "draft" });
  const evAct =
    ev?.outcome === "use_files"
      ? btn("Work from files (no run)", { kind: "files" }, true)
      : ev?.outcome === "use_run_with_gap"
        ? btn("Proceed with gap", { kind: "gap" }, true)
        : null;
  const holds = plan?.steps.filter((s) => s.stepHoldPercent !== null) ?? [];
  const req = vf?.missingPoints ?? [];
  const scope = [p.evidenceScope?.issuer, p.evidenceScope?.period ?? ev?.query?.period]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="flex flex-col gap-3">
      {r && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="grid gap-1">
            <label htmlFor={modeId} className={SUB}>
              Workflow mode
            </label>
            <select
              id={modeId}
              aria-label="Chain mode"
              value={r.mode}
              disabled={wfDis}
              className={`${CTL} px-2 py-1 text-small text-[var(--cs-ink)]`}
              onChange={(e) => {
                p.onAction({ kind: "mode", mode: e.target.value as V2.ChainMode });
              }}
            >
              <option value="auto">Auto</option>
              <option value="guided">Guided</option>
              <option value="grill">Grill</option>
            </select>
          </div>
          {r.skills.some((s) => s.id === "check-evidence" || s.requiresEvidenceCheck) &&
            btn("Check evidence", { kind: "check" }, true)}
          {r.skills.some((s) => s.mode === "read" || s.mode === "plan") &&
            btn("Plan workflow", { kind: "plan" }, Boolean(plan || ev))}
          {r.skills.some((s) => s.mode === "draft_run") && draftBtn}
        </div>
      )}
      {err && (
        <div role="alert" className="cs-ops-card text-xs text-[var(--color-error-text)]">
          {err}
        </div>
      )}
      {warn && (
        <Alert
          tone="warning"
          title="Private figure warning"
          action={
            <div className={ROW}>
              {btn("Send anyway", { kind: "warn_send" })}
              {btn("Cancel", { kind: "warn_cancel" }, true)}
            </div>
          }
        >
          {warn.matchedCount > 0
            ? `This message contains ${String(warn.matchedCount)} ` +
              `figure${warn.matchedCount === 1 ? "" : "s"} `
            : "This message may contain figures "}
          that also {warn.matchedCount === 1 ? "appears" : "appear"} in your private files.
          {warn.scanIncomplete ? " Only the most recent private files were checked." : ""}
        </Alert>
      )}
      {ev && (
        <Card t="Evidence check" r={tag(evC, evidenceLabel(ev))}>
          {/* Preserve the existing readiness outcome in the DOM for compatibility. */}
          {ev.label === ev.outcome && <span hidden>{ev.label}</span>}
          {scope && <p className={SUB}>Checked scope · {scope}</p>}
          {ev.outcome === "use_run_with_gap" ? (
            <ul className="flex flex-col gap-1 text-xs text-[var(--color-warning-text)]">
              {ev.gaps.map((g) => (
                <li key={g.field}>{gapSentence(g)}</li>
              ))}
            </ul>
          ) : (
            <p className={SUB}>
              {ev.outcome === "draft_run"
                ? "No retained run. Draft a run."
                : ev.outcome === "use_files"
                  ? "No retained run. Work from files or draft a run."
                  : "Retained run available. No gaps reported for checked fields."}
            </p>
          )}
          {(evAct || ev.outcome === "draft_run") && (
            <div className={ROW}>
              {evAct}
              {draftBtn}
            </div>
          )}
        </Card>
      )}
      {plan && (
        <Card
          t="Workflow plan"
          r={
            <>
              {tag("sky", cap(plan.mode))}
              <span className={`font-medium ${SUB}`}>
                {`Hold: ${plan.holdPercent ?? "Unavailable"}`}
                {plan.fitsBudget ? "" : " (exceeds remaining budget)"}
              </span>
            </>
          }
        >
          <Pipeline
            label="Planned chain"
            legend={false}
            stages={[
              {
                name: "Planned chain",
                nodes: plan.steps.map((step) => ({
                  id: String(step.idx),
                  name: stepName(step, topicNames),
                  state: "queued",
                  ...(step.stepHoldPercent ? { detail: `Hold ${step.stepHoldPercent}` } : {}),
                })),
              },
            ]}
          />
          {holds.length > 0 && (
            <ul className={`flex flex-wrap gap-3 ${SUB}`}>
              {holds.map((s) => (
                <li key={s.idx}>{`${skillLabel(s.skillId)}: ${s.stepHoldPercent ?? ""}`}</li>
              ))}
            </ul>
          )}
          <div className="flex justify-end">{btn("Start", { kind: "start", plan })}</div>
        </Card>
      )}
      {chains.map((c) => {
        const next = nextWorkflowStep(c);
        const current =
          c.steps.find((step) => step.state === "running") ??
          next ??
          c.steps.find((step) => step.state !== "ready");
        const confirm = c.mode === "grill" && c.state === "needs_you" ? next?.idx : undefined;
        const awaitsView =
          next !== undefined && vf?.chainId === c.id && vf.rev === c.rev && vf.stepIdx === next.idx;
        const label =
          confirm !== undefined
            ? "Confirm step"
            : next?.state === "stopped"
              ? "Resume step"
              : "Continue";
        return (
          <Card
            key={c.id}
            t="Chain"
            r={
              <>
                {tag("sky", cap(c.mode))}
                {(c.state !== "stopped" || !c.steps.some((step) => step.state === "stopped")) &&
                  tag(tone(c.state), PIPE[c.state][1])}
                {c.state === "ready" && <span className={SUB}>Done</span>}
                {c.steps.length > 0 && (
                  <>
                    <span className={SUB}>
                      {c.steps.filter((step) => step.state === "ready").length} of {c.steps.length}{" "}
                      complete
                    </span>
                    {current && (
                      <span className={SUB}>
                        Step {current.idx + 1} of {c.steps.length}
                      </span>
                    )}
                  </>
                )}
                {c.thesisDrift?.stale && (
                  <span className="text-xs font-medium text-[var(--color-warning-text)]">
                    {c.thesisDrift.label ??
                      `written against version ${String(c.thesisDrift.pinnedN)}`}
                  </span>
                )}
                {c.thesisDrift?.stale && btn("Re-run", { kind: "rerun", chain: c }, true)}
              </>
            }
          >
            <ChainProgress steps={c.steps} topicNames={topicNames} />
            {c.state !== "ready" && c.state !== "failed" && (
              <div className={`${ROW} justify-end`}>
                {awaitsView && <span className={SUB}>Record your view first to continue</span>}
                {btn(
                  label,
                  {
                    kind: "continue",
                    chain: c,
                    ...(confirm === undefined ? {} : { confirmStepIdx: confirm }),
                  },
                  false,
                  c.state === "running" || awaitsView,
                )}
              </div>
            )}
          </Card>
        );
      })}
      {vf && (
        <Card t={vf.topicLabel ? `Your view first — ${vf.topicLabel}` : "View-first notes"}>
          <form
            key={`${vf.chainId}:${String(vf.stepIdx ?? "")}:${String(vf.rev ?? "")}:${vf.topicKey ?? ""}:${vf.missingPoints.join(",")}`}
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (wfDis) return;
              const fd = new FormData(e.currentTarget);
              const values: Partial<Record<V2.ViewFirstPoint, string>> = {};
              VF.forEach(([pt]) => {
                const v = fd.get(pt);
                if (typeof v === "string" && v.trim()) values[pt] = v.trim();
              });
              const { chainId, stepIdx, rev, topicKey } = vf;
              p.onAction({
                kind: "vf",
                chainId,
                values,
                ...(stepIdx === undefined ? {} : { stepIdx }),
                ...(rev === undefined ? {} : { rev }),
                ...(topicKey === undefined ? {} : { topicKey }),
              });
            }}
          >
            <div className="grid grid-cols-1 items-end gap-3 min-[480px]:grid-cols-2">
              {VF.map(([pt, label]) => (
                <label key={pt} className={`flex flex-col gap-1 font-medium ${SUB}`}>
                  {label}
                  <input name={pt} required={req.includes(pt)} disabled={wfDis} className={INP} />
                </label>
              ))}
            </div>
            <div className="sticky bottom-0 z-10 -mx-[var(--cs-pad-card)] -mb-[var(--cs-pad-card)] flex justify-end rounded-b-[var(--cs-radius-card)] border-t border-border-subtle bg-[var(--cs-surface)] px-[var(--cs-pad-card)] py-2">
              <Button type="submit" size="sm" isDisabled={wfDis}>
                Save view-first
              </Button>
            </div>
          </form>
        </Card>
      )}
      {rds.length > 0 && (
        <Card t="Run drafts">
          <ul className="flex flex-col gap-2">
            {rds.map((d) => (
              <li key={d.id} className={`cs-ops-row ${ROW} justify-between`}>
                <div className={ROW}>
                  <span className="text-xs font-medium text-[var(--cs-ink)]">{d.issuerName}</span>
                  <span className={SUB}>{purposeLabel(d.purpose)}</span>
                  {d.label && tag(d.label === "private" ? "warning" : "gray", cap(d.label))}
                  {tag(tone(d.state), cap(d.state))}
                </div>
                {(d.state === "draft" || d.state === "queued") && isSafeStartHref(d.deepLink) ? (
                  <a
                    href={d.deepLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={`${CTL} px-3 py-1.5 text-sm font-semibold text-[var(--cs-accent)]`}
                  >
                    Open Start run
                  </a>
                ) : (
                  <span className={SUB}>Start run link unavailable</span>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
