import { type FormEvent, type ReactNode, useId } from "react";
import { Alert } from "@/components/alert/Alert";
import type { BadgeColors } from "@/components/base/badges/badge-types";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Pipeline, type PipelineStage, type PipelineState } from "@/components/pipeline/Pipeline";
import type {
  ChainMode, ChainPlanReply, ChainReply, ChainStepState, EvidenceReply, RunDraftReply,
  ViewFirstPoint,
} from "./apiV2";

export type WorkflowAction =
  | { kind: "files" | "gap" | "draft" | "warn_send" | "warn_cancel" | "check" | "plan" }
  | { kind: "mode"; mode: ChainMode }
  | { kind: "start"; plan: ChainPlanReply }
  | { kind: "continue" | "rerun"; chain: ChainReply }
  | { kind: "vf"; chainId: string; values: Partial<Record<ViewFirstPoint, string>> };

type Props = {
  busy?: boolean;
  evidence?: EvidenceReply | null;
  plan?: ChainPlanReply | null;
  chains?: readonly ChainReply[];
  runDrafts?: readonly RunDraftReply[];
  viewFirstTarget?: { chainId: string; missingPoints: readonly ViewFirstPoint[] } | null;
  privateWarning?: { matchedCount: number; scanIncomplete: boolean } | null;
  workflowError?: string | null;
  ready?: { mode: ChainMode; check: boolean; plan: boolean; draft: boolean } | null;
  onAction: (action: WorkflowAction) => void;
};

const MODES: readonly ChainMode[] = ["auto", "guided", "grill"];
const PIPE: Record<ChainStepState, [PipelineState, string]> = {
  queued: ["queued", "Queued"], running: ["running", "Running"],
  needs_you: ["blocked", "Needs you"], blocked: ["blocked", "Blocked"],
  stopped: ["failed", "Stopped"], failed: ["failed", "Failed"], ready: ["delivered", "Ready"],
};
const VF: readonly [ViewFirstPoint, string][] = [
  ["direction", "Direction"], ["call", "The call"],
  ["order_of_names", "Order of names"], ["what_would_change", "What would change the view"],
];
const ROW = "flex flex-wrap items-center gap-2";
const SUB = "text-xs text-[var(--cs-ink-secondary)]";
const TXT = "text-small text-[var(--cs-ink-secondary)]";
const CTL = "rounded border border-[var(--cs-border-control)] bg-[var(--cs-surface)]";
const INK = "text-small font-medium text-[var(--cs-ink)]";
const ERR = "cs-ops-card text-xs text-[var(--color-error-text)]";
const cap = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);
const TONE: Record<string, BadgeColors> = {
  ready: "success", running: "brand", failed: "error", queued: "gray", draft: "gray",
};
const Card = ({ t, r, children }: { t: string; r?: ReactNode; children: ReactNode }) => (
  <section aria-label={t} className="cs-ops-card flex flex-col gap-3 shadow-none">
    <div className={`${ROW} justify-between`}>
      <h2 className="text-sm font-semibold text-[var(--cs-ink)]">{t}</h2>{r}
    </div>{children}
  </section>
);
const toStage = (
  name: string,
  steps: readonly (ChainPlanReply["steps"][number] | ChainReply["steps"][number])[],
): readonly PipelineStage[] => [{
  name,
  nodes: steps.map((s) => {
    const st: ChainStepState = "state" in s ? s.state : "queued";
    const det = "stepHoldPercent" in s && s.stepHoldPercent ? `Hold ${s.stepHoldPercent}` : "";
    return {
      id: String(s.idx), name: s.topicKey ? `${s.skillId} · ${s.topicKey}` : s.skillId,
      state: PIPE[st][0], word: PIPE[st][1],
      ...(st === "stopped" || st === "failed" ? { stopped: true } : {}),
      ...(det ? { detail: det } : {}),
    };
  }),
}];

export function WorkflowCards(p: Props) {
  const { busy = false, evidence: ev = null, plan = null, chains = [], runDrafts = [] } = p;
  const { viewFirstTarget: vf = null, privateWarning: warn = null, workflowError: err = null } = p;
  const vfId = useId();
  if (!ev && !plan && !chains.length && !runDrafts.length && !vf && !warn && !err && !p.ready)
    return null;
  const n = warn?.matchedCount ?? 0;
  const evC: BadgeColors =
    ev?.outcome === "use_run" ? "success" : ev?.outcome === "use_run_with_gap" ? "warning" : "gray";
  const btn = (l: string, a: WorkflowAction, sec = false, dis = false) => (
    <Button
      size="sm" color={sec ? "secondary" : "primary"} isDisabled={busy || dis}
      onPress={() => { p.onAction(a); }}
    >{l}</Button>
  );
  const actRow = (l: string, a: WorkflowAction) => (
    <div className={ROW}>{btn(l, a)}{btn("Draft a new run", { kind: "draft" }, true)}</div>
  );
  const onVf = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!vf) return;
    const fd = new FormData(e.currentTarget);
    const values = Object.fromEntries(
      VF.flatMap(([pt]) => {
        const v = fd.get(pt);
        return typeof v === "string" && v.trim() ? [[pt, v.trim()]] : [];
      }),
    ) as Partial<Record<ViewFirstPoint, string>>;
    p.onAction({ kind: "vf", chainId: vf.chainId, values });
  };
  const ps = plan ? toStage("Plan", plan.steps) : [];
  return (
    <div className="flex flex-col gap-3">
      {p.ready && (
        <div className={`${ROW} justify-end`}>
          <select
            aria-label="Chain mode" value={p.ready.mode} disabled={busy}
            className={`${CTL} px-2 py-1 text-xs`}
            onChange={(e) => { p.onAction({ kind: "mode", mode: e.target.value as ChainMode }); }}
          >
            {MODES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          {p.ready.check && btn("Check evidence", { kind: "check" }, true)}
          {p.ready.plan && btn("Plan workflow", { kind: "plan" })}
          {p.ready.draft && btn("Draft a new run", { kind: "draft" }, true)}
        </div>
      )}
      {err && <div role="alert" className={ERR}>{err}</div>}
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
          {n > 0
            ? `This message contains ${String(n)} ${n === 1 ? "figure" : "figures"} ` +
              "that also appear in your private files."
            : "This message may contain figures that also appear in your private files."}
          {warn.scanIncomplete ? " Only the most recent private files were checked." : ""}
        </Alert>
      )}
      {ev && (
        <Card t="Evidence check" r={<Badge size="sm" color={evC}>{ev.label}</Badge>}>
          {ev.runFolder === null && (
            <>
              <p className={TXT}>
                No retained run covers this request. Work from attached files or draft a new run.
              </p>{actRow("Work from files (no run)", { kind: "files" })}
            </>
          )}
          {ev.outcome === "use_run_with_gap" && (
            <>
              <ul className="flex flex-col gap-1 text-small text-[var(--color-warning-text)]">
                {ev.gaps.map((g) => <li key={g.field}>{g.field}: {g.reason}</li>)}
              </ul>{actRow("Proceed with gap", { kind: "gap" })}
            </>
          )}
          {ev.outcome === "use_run" && <p className={TXT}>Retained run covers this request.</p>}
        </Card>
      )}
      {plan && (
        <Card
          t="Workflow plan"
          r={
            <div className={ROW}>
              <Badge size="sm" color="sky">{cap(plan.mode)}</Badge>
              <span className={`font-medium ${SUB}`}>
                {plan.holdPercent !== null ? `Hold: ${plan.holdPercent}` : "Hold: Unavailable"}
                {!plan.fitsBudget ? " (exceeds remaining budget)" : ""}
              </span>
            </div>
          }
        >
          <Pipeline label="Planned chain" flow="none" legend={false} stages={ps} />
          {plan.steps.some((s) => s.stepHoldPercent !== null) && (
            <ul className={`flex flex-wrap gap-3 ${SUB}`}>
              {plan.steps.map((s) => s.stepHoldPercent !== null && (
                <li key={s.idx}>{s.skillId}: {s.stepHoldPercent}</li>
              ))}
            </ul>
          )}
          <div className="flex justify-end">{btn("Start", { kind: "start", plan })}</div>
        </Card>
      )}
      {chains.map((c) => (
        <Card
          key={c.id} t="Chain"
          r={
            <div className={ROW}>
              <Badge size="sm" color="sky">{cap(c.mode)}</Badge>
              <Badge size="sm" color={TONE[c.state] ?? "warning"}>{PIPE[c.state][1]}</Badge>
              {c.thesisDrift?.stale && (
                <>
                  <span className="text-xs font-medium text-[var(--color-warning-text)]">
                    {c.thesisDrift.label ??
                      `written against version ${String(c.thesisDrift.pinnedN)}`}
                  </span>
                  {btn("Re-run", { kind: "rerun", chain: c }, true)}
                </>
              )}
            </div>
          }
        >
          <Pipeline
            label="Chain progress" stages={toStage("Chain", c.steps)}
            flow={c.state === "running" ? "running" : c.state === "ready" ? "delivered" : "none"}
          />
          {c.state !== "ready" && c.state !== "failed" && (
            <div className="flex justify-end">
              {btn("Continue", { kind: "continue", chain: c }, false, c.state === "running")}
            </div>
          )}
        </Card>
      ))}
      {vf && (
        <Card t="View-first notes">
          <form
            key={`${vf.chainId}:${vf.missingPoints.join(",")}`}
            className="flex flex-col gap-3"
            onSubmit={onVf}
          >
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {VF.map(([pt, label]) => (
                <div key={pt} className="flex flex-col gap-1">
                  <label htmlFor={`${vfId}-${pt}`} className={`font-medium ${SUB}`}>{label}</label>
                  <input
                    id={`${vfId}-${pt}`} name={pt} type="text"
                    required={vf.missingPoints.includes(pt)} disabled={busy}
                    className={`w-full ${CTL} px-3 py-1.5 text-small text-[var(--cs-ink)]`}
                  />
                </div>
              ))}
            </div>
            <div className="flex justify-end">
              <Button type="submit" size="sm" isDisabled={busy}>Save view-first</Button>
            </div>
          </form>
        </Card>
      )}
      {runDrafts.length > 0 && (
        <Card t="Run drafts">
          <ul className="flex flex-col gap-2">
            {runDrafts.map((d) => (
              <li key={d.id} className={`cs-ops-row ${ROW} justify-between`}>
                <div className={ROW}>
                  <span className={INK}>{d.issuerName}</span>
                  <span className={SUB}>{d.purpose}</span>
                  <Badge size="sm" color={d.label === "private" ? "warning" : "gray"}>
                    {d.label === "private" ? "Private" : "Public"}
                  </Badge>
                  <Badge size="sm" color={TONE[d.state] ?? "warning"}>{cap(d.state)}</Badge>
                </div>
                <a
                  href={d.deepLink} target="_blank" rel="noopener noreferrer"
                  className={`${CTL} px-3 py-1.5 text-sm font-semibold text-[var(--cs-accent)]`}
                >Open Start run</a>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
