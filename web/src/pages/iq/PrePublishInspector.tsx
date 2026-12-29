import { useId, useState, type SubmitEvent } from "react";
import { Button } from "@/components/base/buttons/button";
import type {
  OmittedOperationItem,
  PublicationReceipt,
  PublishPreviewReply,
} from "../connected/api/notesApi";

export type ClaimCheck = {
  id: string;
  kind: "Cited" | "Derived" | "Analyst";
  label: string;
  status: "verified" | "mismatch" | "unchecked";
  detail?: string; // Reader-facing explanation. Exact operands belong in Trace.
};

const POLICY_HOLD = "Publication is on hold until the owner’s publication policy is approved.";
export const PUBLICATION_AUTHORITY_HOLD =
  "Publication is on hold until an owner-signed publication policy and activation record apply.";

type LivePreview = {
  reply?: PublishPreviewReply;
  changed: boolean;
  checking: boolean;
  failed: boolean;
  retryable: boolean;
  eligibleRowsOnly: boolean;
  onAudienceChange: (audience: readonly number[]) => void;
  onPreviewAuthorOnly?: () => void;
  onRowsOnlyChange: (rowsOnly: boolean) => void;
  onRetry: () => void;
};

export function formatUtcTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function TraceValue({
  label,
  value,
  copyLabel = `Copy ${label.toLowerCase()}`,
}: {
  label: string;
  value: string;
  copyLabel?: string;
}) {
  const [feedback, setFeedback] = useState<{ value: string; message: string }>();
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback({ value, message: `${label} copied.` });
    } catch {
      setFeedback({ value, message: `Could not copy ${label.toLowerCase()}.` });
    }
  }
  return (
    <div className="grid min-w-0 gap-1">
      <dt className="font-medium text-text-primary">{label}</dt>
      <dd className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <span className="min-w-0 wrap-anywhere">{value}</span>
        <Button
          type="button"
          color="tertiary"
          size="sm"
          aria-label={copyLabel}
          onPress={() => {
            void copy();
          }}
        >
          Copy
        </Button>
        <span role="status">{feedback?.value === value ? feedback.message : ""}</span>
      </dd>
    </div>
  );
}

function PinnedRuns({ pins }: { pins: readonly Record<string, unknown>[] }) {
  return (
    <div className="grid min-w-0 gap-1">
      <dt className="font-medium text-text-primary">Pinned runs</dt>
      <dd>
        {pins.length === 0 ? (
          <span>No pinned runs.</span>
        ) : (
          <ul className="grid gap-2">
            {pins.map(({ run_id, folder, issuerKey, digest }, index) => {
              const run = typeof run_id === "string" && run_id ? run_id : folder;
              const identifier =
                typeof run === "string" && run ? run : `pinned run ${String(index + 1)}`;
              return (
                <li key={index} className="grid min-w-0 gap-1 border-s border-border-hairline ps-3">
                  <dl className="grid gap-1">
                    {typeof run === "string" && run && (
                      <TraceValue label="Run" value={run} copyLabel={`Copy run ${identifier}`} />
                    )}
                    {typeof issuerKey === "string" && (
                      <TraceValue
                        label="Issuer"
                        value={issuerKey}
                        copyLabel={`Copy issuer for ${identifier}`}
                      />
                    )}
                    {typeof digest === "string" && (
                      <TraceValue
                        label="Run digest"
                        value={digest}
                        copyLabel={`Copy run digest for ${identifier}`}
                      />
                    )}
                  </dl>
                </li>
              );
            })}
          </ul>
        )}
      </dd>
    </div>
  );
}

export function PublicationTrace({
  trace,
  operationId,
}: {
  trace?: PublishPreviewReply["trace"] | PublicationReceipt["trace"];
  operationId?: string | null;
}) {
  if (!trace && !operationId) return null;
  const operation = operationId || (trace && "operationId" in trace ? trace.operationId : null);
  return (
    <details className="min-w-0 text-small text-text-secondary">
      <summary className="min-h-8 cursor-pointer py-1 font-medium">Publication trace</summary>
      <dl className="grid gap-2">
        {operation && <TraceValue label="Operation ID" value={operation} />}
        {trace?.policyDigest && <TraceValue label="Policy digest" value={trace.policyDigest} />}
        {trace?.contentDigest && <TraceValue label="Content digest" value={trace.contentDigest} />}
        {trace?.buildSha && <TraceValue label="Build SHA" value={trace.buildSha} />}
        {trace?.venue && <TraceValue label="Venue" value={trace.venue} />}
        {trace && <PinnedRuns pins={trace.pins} />}
      </dl>
    </details>
  );
}

export function PublicationOmissions({ items }: { items: readonly OmittedOperationItem[] }) {
  return (
    <div className="grid gap-1 rounded-lg border border-warning-edge bg-warning-fill p-3 text-small text-warning-text">
      <p className="font-medium">Eligible source rows only — omitted unsupported operations:</p>
      {items.length > 0 && (
        <ul className="grid list-disc gap-1 ps-5">
          {items.map((item) => (
            <li className="wrap-anywhere" key={`${item.id}:${item.operation}`}>
              {item.label.replace(/\.$/u, "")} ({item.operation})
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function PreviewDetails({
  live,
  busy,
  audienceLabels,
}: {
  live: LivePreview;
  busy: boolean;
  audienceLabels: readonly string[];
}) {
  const { reply, changed, checking, failed, eligibleRowsOnly, onAudienceChange, onRowsOnlyChange } =
    live;
  if (changed)
    return <p role="status">Save draft to refresh pre-publish checks before publishing.</p>;
  if (!reply && !checking && !failed) return null;
  const status = checking ? (
    <p role="status">Checking publication readiness…</p>
  ) : failed ? (
    <p role="alert">Pre-publish checks are unavailable.</p>
  ) : null;
  if (!reply) return status;
  const { availableAudience, intendedAudience, unsupportedOperations } = reply;
  return (
    <div className="grid min-w-0 justify-items-start gap-3 text-small text-text-primary">
      {status}
      {reply.authorityState === "held" ? (
        <p role="status">{PUBLICATION_AUTHORITY_HOLD}</p>
      ) : (
        <span className="rounded-md bg-pastel-blue-fill px-2 py-1 font-medium text-pastel-blue-ink">
          Controlled proof (D04a)
        </span>
      )}
      {(availableAudience.length <= 1 || audienceLabels.some((label) => !label)) && (
        <p className="wrap-anywhere">
          <span className="font-medium">Intended audience</span> ·{" "}
          {audienceLabels.map((label) => label || "Name unavailable").join(", ")}
        </p>
      )}
      {availableAudience.length > 1 && (
        <fieldset className="grid min-w-0 gap-1" disabled={busy}>
          <legend className="font-medium">Intended audience</legend>
          {availableAudience.map(({ id, label }) => {
            const selected = intendedAudience.includes(id);
            return (
              <label key={id} className="flex min-h-8 items-center gap-2 wrap-anywhere">
                <input
                  type="checkbox"
                  checked={selected}
                  disabled={selected && intendedAudience.length === 1}
                  aria-disabled={checking || undefined}
                  onChange={() => {
                    if (checking) return;
                    onAudienceChange(
                      selected
                        ? intendedAudience.filter((value) => value !== id)
                        : [...intendedAudience, id],
                    );
                  }}
                />
                {label}
              </label>
            );
          })}
        </fieldset>
      )}
      {reply.resolverStatus === "unavailable" && (
        <p role="alert">Source evidence is unavailable for publication checks.</p>
      )}
      {unsupportedOperations.length > 0 && !eligibleRowsOnly && (
        <div
          role="alert"
          className="grid gap-1 rounded-lg border border-error-edge bg-error-fill p-3 text-error-text"
        >
          <p className="font-medium">
            Unsupported derived operations cannot be published under the v2 policy.
          </p>
          <ul className="grid list-disc gap-1 ps-5">
            {unsupportedOperations.map((item) => (
              <li className="wrap-anywhere" key={`${item.id}:${item.operation}`}>
                {item.label.replace(/\.$/u, "")} ({item.operation})
              </li>
            ))}
          </ul>
        </div>
      )}
      {eligibleRowsOnly && <PublicationOmissions items={reply.omittedOperations} />}
      {(eligibleRowsOnly || reply.canPreviewEligibleRowsOnly) && (
        <Button
          type="button"
          color="secondary"
          size="sm"
          isDisabled={busy}
          aria-disabled={checking || undefined}
          onPress={() => {
            if (checking) return;
            onRowsOnlyChange(!eligibleRowsOnly);
          }}
        >
          {eligibleRowsOnly ? "Return to full draft preview" : "Preview eligible source rows only"}
        </Button>
      )}
      <PublicationTrace trace={reply.trace} />
    </div>
  );
}

export function UncheckedProseBadge() {
  return (
    <span className="inline-block rounded-md bg-surface-subtle px-2 py-1 text-small font-medium text-text-primary">
      Analyst prose — unchecked
    </span>
  );
}

function ClaimRow({ claim }: { claim: ClaimCheck }) {
  return (
    <li className="min-w-0 wrap-break-word">
      <span className="mr-2 inline-flex min-h-8 min-w-8 items-center rounded-md bg-surface-subtle px-2 text-small font-medium text-text-primary">
        {claim.kind}
      </span>{" "}
      <span className="tabular-nums">{claim.label}</span>
      {claim.kind !== "Analyst" && claim.status !== "mismatch" && (
        <span className="ml-2 text-text-secondary">
          {claim.status === "verified" ? "Verified" : "Unchecked"}
        </span>
      )}
      {claim.detail && <p className="max-w-[74ch]">{claim.detail}</p>}
    </li>
  );
}

export default function PrePublishInspector({
  noteId,
  claims,
  mismatches,
  mnpiBlocked,
  mnpiDetail,
  uncheckedProse,
  serverBlock,
  announcePolicyHold = false,
  policyHoldDisabled = false,
  busy,
  canPublish,
  live,
  onPublish,
}: {
  noteId: number;
  claims?: readonly ClaimCheck[];
  mismatches: readonly ClaimCheck[];
  mnpiBlocked?: boolean;
  mnpiDetail?: string;
  uncheckedProse: boolean;
  serverBlock: string | null;
  announcePolicyHold?: boolean;
  policyHoldDisabled?: boolean;
  busy: boolean;
  canPublish: boolean;
  live?: LivePreview;
  onPublish: () => void;
}) {
  const headingId = useId();
  const alertId = useId();
  const policyHoldId = useId();
  const checked = claims?.filter(({ kind, status }) => kind !== "Analyst" && status !== "mismatch");
  const overrides = claims?.filter((claim) => claim.kind === "Analyst");
  const reply = live?.reply;
  const audienceLabels =
    reply?.intendedAudience.map((id) => {
      const name = reply.availableAudience.find((option) => option.id === id)?.label;
      return typeof name === "string" ? name.trim() : "";
    }) ?? [];
  const unresolvedRecipient =
    reply !== undefined &&
    (audienceLabels.length === 0 ||
      audienceLabels.some((label) => !label) ||
      reply.blockingReasons.some(({ code }) => code === "unresolved_recipient"));
  const blocked = Boolean(mnpiBlocked || mismatches.length || serverBlock || unresolvedRecipient);
  const showPolicyHold = !live && canPublish && !blocked;
  const liveBlocked =
    live &&
    (live.changed ||
      live.checking ||
      live.failed ||
      live.retryable ||
      !live.reply?.eligible ||
      !live.reply.previewDigest ||
      live.reply.authorityState === "held" ||
      live.reply.resolverStatus === "unavailable" ||
      (!live.eligibleRowsOnly && live.reply.unsupportedOperations.length > 0));
  const disabled =
    blocked ||
    busy ||
    !canPublish ||
    Boolean(liveBlocked) ||
    (policyHoldDisabled && showPolicyHold);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!disabled) onPublish();
  }

  return (
    <form
      action={`/connected/iq/notes/${String(noteId)}/publish`}
      method="post"
      aria-labelledby={headingId}
      onSubmit={submit}
      className="grid gap-4 border-t border-border-hairline pt-4"
    >
      <h2 id={headingId} className="text-body font-medium text-text-primary">
        Pre-publish checks
      </h2>
      {live && <PreviewDetails live={live} busy={busy} audienceLabels={audienceLabels} />}
      {live?.onPreviewAuthorOnly && (
        <Button
          type="button"
          color="secondary"
          size="sm"
          className="justify-self-start"
          isDisabled={busy}
          onPress={live.onPreviewAuthorOnly}
        >
          Preview for author only
        </Button>
      )}
      {live &&
        !live.changed &&
        !live.checking &&
        (live.failed || live.retryable || reply?.resolverStatus === "unavailable") && (
          <Button
            type="button"
            color="secondary"
            size="sm"
            className="justify-self-start"
            isDisabled={busy}
            onPress={live.onRetry}
          >
            Retry pre-publish checks
          </Button>
        )}
      {blocked && (
        <div
          id={alertId}
          role="alert"
          className="grid gap-2 rounded-lg border border-error-edge bg-error-fill p-3 text-small text-error-text"
        >
          <p className="font-medium">Publishing blocked</p>
          {mnpiBlocked && (
            <p className="max-w-[74ch]">
              {mnpiDetail ??
                "The intended audience is missing access to material non-public information."}
            </p>
          )}
          {mismatches.length > 0 && (
            <>
              <p>These claims disagree with their evidence.</p>
              <ul className="grid gap-1">
                {mismatches.map((claim) => (
                  <ClaimRow key={claim.id} claim={claim} />
                ))}
              </ul>
            </>
          )}
          {serverBlock && <p className="max-w-[74ch]">{serverBlock}</p>}
          {unresolvedRecipient && (
            <p className="max-w-[74ch]">
              Every intended recipient must resolve to an identifiable account before publication.
            </p>
          )}
        </div>
      )}
      {showPolicyHold && (
        <p id={policyHoldId} className="text-small text-text-secondary">
          {!announcePolicyHold && POLICY_HOLD}
          <span aria-live="polite">{announcePolicyHold ? POLICY_HOLD : null}</span>
        </p>
      )}
      {checked && checked.length > 0 && (
        <ul className="grid gap-1 text-small text-text-primary" aria-label="Claim checks">
          {checked.map((claim) => (
            <ClaimRow key={claim.id} claim={claim} />
          ))}
        </ul>
      )}
      {(uncheckedProse || (overrides && overrides.length > 0)) && (
        <section className="grid gap-2 rounded-lg border border-border-hairline bg-surface-subtle p-3 text-small text-text-secondary">
          <h3 className="font-medium text-text-primary">Analyst reconciliation</h3>
          <div>
            <UncheckedProseBadge />
          </div>
          <p>Prose figures and overrides are published as analyst statements.</p>
          {overrides && overrides.length > 0 && (
            <ul className="grid gap-1">
              {overrides.map((claim) => (
                <ClaimRow key={claim.id} claim={claim} />
              ))}
            </ul>
          )}
        </section>
      )}
      {!live && claims === undefined && !blocked && (
        <p className="text-small text-text-secondary">
          Claim checks are unavailable in this view. The server checks provenance on publication.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          size="sm"
          className="min-h-8 min-w-8"
          isDisabled={disabled}
          aria-describedby={blocked ? alertId : showPolicyHold ? policyHoldId : undefined}
        >
          Publish
        </Button>
      </div>
    </form>
  );
}
