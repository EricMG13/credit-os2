import { useId, type SubmitEvent } from "react";
import { Button } from "@/components/base/buttons/button";

export type ClaimCheck = {
  id: string;
  kind: "Cited" | "Derived" | "Analyst";
  label: string;
  status: "verified" | "mismatch" | "unchecked";
  detail?: string; // Reader-facing explanation. Exact operands belong in Trace.
};

const POLICY_HOLD = "Publication is on hold until the owner’s publication policy is approved.";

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
  onPublish: () => void;
}) {
  const headingId = useId();
  const alertId = useId();
  const policyHoldId = useId();
  const checked = claims?.filter(({ kind, status }) => kind !== "Analyst" && status !== "mismatch");
  const overrides = claims?.filter((claim) => claim.kind === "Analyst");
  const blocked = Boolean(mnpiBlocked || mismatches.length || serverBlock);
  const showPolicyHold = canPublish && !blocked;
  const disabled = blocked || busy || !canPublish || (policyHoldDisabled && showPolicyHold);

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
      {claims === undefined && !blocked && (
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
