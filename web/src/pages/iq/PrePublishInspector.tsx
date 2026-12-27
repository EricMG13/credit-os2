import { useId, type SubmitEvent } from "react";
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
  failed: boolean;
  eligibleRowsOnly: boolean;
  onAudienceChange: (audience: readonly number[]) => void;
  onRowsOnlyChange: (rowsOnly: boolean) => void;
  onRetry: () => void;
};

export function PublicationTrace({
  trace,
  operationId,
}: {
  trace?: PublishPreviewReply["trace"] | PublicationReceipt["trace"];
  operationId?: string | null;
}) {
  if (!trace && !operationId) return null;
  return (
    <details className="min-w-0 text-small text-text-secondary">
      <summary className="min-h-8 cursor-pointer py-1 font-medium">Publication trace</summary>
      <pre className="whitespace-pre-wrap wrap-anywhere">
        {JSON.stringify({ ...trace, ...(operationId ? { operationId } : {}) }, null, 2)}
      </pre>
    </details>
  );
}

export function PublicationOmissions({ items }: { items: readonly OmittedOperationItem[] }) {
  return (
    <div className="grid gap-1 rounded-lg border border-warning-edge bg-warning-fill p-3 text-small text-warning-text">
      <p className="font-medium">Eligible source rows only — omitted unsupported operations:</p>
      <ul className="grid list-disc gap-1 ps-5">
        {items.map((item) => (
          <li className="wrap-anywhere" key={`${item.id}:${item.operation}`}>
            {item.label} ({item.operation})
          </li>
        ))}
      </ul>
    </div>
  );
}

function PreviewDetails({ live, busy }: { live: LivePreview; busy: boolean }) {
  const { reply, changed, failed, eligibleRowsOnly, onAudienceChange, onRowsOnlyChange, onRetry } =
    live;
  if (changed)
    return <p role="status">Save draft to refresh pre-publish checks before publishing.</p>;
  if (failed)
    return (
      <div className="grid justify-items-start gap-2">
        <p role="alert">Pre-publish checks are unavailable.</p>
        <Button type="button" color="secondary" size="sm" onPress={onRetry}>
          Retry pre-publish checks
        </Button>
      </div>
    );
  if (!reply) return <p role="status">Checking publication readiness…</p>;
  const { availableAudience, intendedAudience, unsupportedOperations } = reply;
  const audienceLabels = intendedAudience.map(
    (id) => availableAudience.find((option) => option.id === id)?.label,
  );
  return (
    <div className="grid min-w-0 justify-items-start gap-3 text-small text-text-primary">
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
          {audienceLabels.map((label) => label ?? "Name unavailable").join(", ")}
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
                  onChange={() => {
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
                {item.label} ({item.operation})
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
          onPress={() => {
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
  const blocked = Boolean(mnpiBlocked || mismatches.length || serverBlock);
  const showPolicyHold = !live && canPublish && !blocked;
  const liveBlocked =
    live &&
    (live.changed ||
      live.failed ||
      !live.reply?.eligible ||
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
      {live && <PreviewDetails live={live} busy={busy} />}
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
