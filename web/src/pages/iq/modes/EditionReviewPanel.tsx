import { useCallback, useId, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { RequestError } from "../../connected/api";
import {
  notesApi,
  type DispositionInput,
  type DocPin,
  type DocVersion,
  type NoteReviewsResponse,
  type ReviewEvent,
} from "../../connected/api/notesApi";
import { useResource } from "../../connected/useResource";

const REASON_REQUIRED = "Enter a reason for recording No change.";
const PANEL = "space-y-3 rounded-lg border border-border-hairline bg-surface-card p-4 text-sm";
const FIELD = "rounded-md border border-border-hairline bg-surface-card p-2 text-text-primary";

function reviewError(error: unknown) {
  if (error instanceof RequestError) {
    if (error.status === 422 && error.message === "reason_required") return REASON_REQUIRED;
    if (error.status === 422 && error.message === "executed_basis_required")
      return "Publish the linked edition with the executed document as the current basis for the bound claim.";
    if (error.status === 409 && error.message === "revision_conflict")
      return "This review has changed. Refresh the edition before trying again.";
    if (error.status === 403 && error.message === "author_confirmation_required")
      return "Only the author can mark this review Revised.";
  }
  return "The disposition could not be recorded.";
}

function ReviewFinding({ event }: { event: ReviewEvent }) {
  return (
    <>
      <p className="font-medium text-text-primary">
        {event.triggerKind === "signal_spread" ? "Signal spread" : "Executed terms"}
      </p>
      <p className="text-text-secondary">{event.evidence.summary}</p>
      {event.triggerKind === "signal_spread" ? (
        <p className="tabular-nums text-text-secondary">
          {event.evidence.deltaBps.startsWith("-") ? "" : "+"}
          {event.evidence.deltaBps} bps
        </p>
      ) : (
        <div className="flex flex-wrap gap-3">
          <Button size="sm" color="link-color" href={event.evidence.preliminaryUrl}>
            Preliminary document
          </Button>
          <Button size="sm" color="link-color" href={event.evidence.executedUrl}>
            Executed document
          </Button>
        </div>
      )}
    </>
  );
}

type ReviewActions = {
  successorNoteId?: number;
  onStartRevision: (event: ReviewEvent) => void;
  onDisposition: (event: ReviewEvent) => void;
};

function ReviewRow({
  event,
  noteId,
  successorNoteId,
  onStartRevision,
  onDisposition,
}: ReviewActions & { event: ReviewEvent; noteId: number }) {
  const reasonId = useId();
  const errorId = useId();
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [recorded, setRecorded] = useState<ReviewEvent>();
  const buttonProps = { size: "sm", color: "secondary", isDisabled: busy } as const;
  const carried = event.originNoteId !== null && event.originNoteId !== noteId;
  const successor = successorNoteId ?? (carried ? noteId : undefined);

  async function record(disposition: DispositionInput["disposition"]) {
    const trimmed = reason.trim();
    if (disposition === "no_change" && !trimmed) {
      setError(REASON_REQUIRED);
      return;
    }
    setError("");
    setBusy(true);
    const result = await notesApi
      .recordDisposition(noteId, event.eventId, {
        disposition,
        expected_event_rev: event.eventRev,
        operation_id: crypto.randomUUID(),
        reason: disposition === "no_change" ? trimmed : undefined,
        successor_note_id: disposition === "revised" ? successor : undefined,
      })
      .catch((failure: unknown) => {
        setError(reviewError(failure));
      });
    setBusy(false);
    if (result) {
      setRecorded(result.event);
      onDisposition(result.event);
    }
  }

  return (
    <li className="space-y-2 border-t border-border-hairline py-3">
      <ReviewFinding event={event} />
      {recorded ? (
        <p role="status">{recorded.status === "no_change" ? "No change recorded." : "Revised."}</p>
      ) : (
        <>
          {event.canNoChange && (
            <div className="grid max-w-md gap-1">
              <label htmlFor={reasonId}>Reason for No change</label>
              <textarea
                id={reasonId}
                className={FIELD}
                value={reason}
                disabled={busy}
                aria-invalid={error === REASON_REQUIRED || undefined}
                aria-describedby={error === REASON_REQUIRED ? errorId : undefined}
                onChange={(change) => {
                  setReason(change.target.value);
                  if (error === REASON_REQUIRED) setError("");
                }}
              />
            </div>
          )}
          {error && (
            <p id={errorId} role="alert">
              {error}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {event.canNoChange && (
              <Button {...buttonProps} onPress={() => void record("no_change")}>
                Record No change
              </Button>
            )}
            {event.canMarkRevised && successor !== undefined && (
              <Button {...buttonProps} onPress={() => void record("revised")}>
                Mark Revised
              </Button>
            )}
            {event.canRevise && (
              <Button
                {...buttonProps}
                onPress={() => {
                  onStartRevision(event);
                }}
              >
                Start linked revision
              </Button>
            )}
          </div>
        </>
      )}
    </li>
  );
}

const STATUS = { open: "Open", no_change: "No change", revised: "Revised", withdrawn: "Withdrawn" };

export function EditionReviewPanel({
  summary,
  ...actions
}: ReviewActions & { summary: NoteReviewsResponse }) {
  return (
    <section className={PANEL} aria-label="Edition reviews">
      <h2 className="font-semibold text-text-primary">Edition reviews</h2>
      {summary.feedsAllowlistEmpty && <p>{summary.manualFallback}</p>}
      {summary.openItems.length > 0 && (
        <ul>
          {summary.openItems.map((event) => (
            <ReviewRow
              key={`${String(summary.noteId)}:${event.eventId}:${String(event.eventRev)}`}
              noteId={summary.noteId}
              event={event}
              {...actions}
            />
          ))}
        </ul>
      )}
      {summary.historyItems.length > 0 && (
        <details>
          <summary className="cursor-pointer font-medium">Review history</summary>
          <ul className="mt-2">
            {summary.historyItems.map((event) => (
              <li key={event.eventId} className="space-y-1 border-t border-border-hairline py-2">
                <ReviewFinding event={event} />
                <p className="text-text-secondary">{STATUS[event.status]}</p>
                {event.dispositionReason && <p>{event.dispositionReason}</p>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

type BasisSelectorProps = {
  noteId: number;
  rev: number;
  canEdit: boolean;
  onPinned: (rev: number) => void;
};

export function DocumentBasisSelector({ canEdit, ...props }: BasisSelectorProps) {
  return canEdit ? <DraftBasis key={props.noteId} {...props} /> : null;
}

function DraftBasis({ noteId, rev, onPinned }: Omit<BasisSelectorProps, "canEdit">) {
  const fieldId = useId();
  const [selectedId, setSelectedId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const loadPins = useCallback(
    async (signal: AbortSignal) => ({ ...(await notesApi.listDocPins(noteId, signal)), rev }),
    [noteId, rev],
  );
  const pins = useResource(loadPins);
  const current = pins.value?.pins.filter((pin) => pin.role === "current_basis") ?? [];
  const basisFor = (doc: DocVersion): DocPin | undefined =>
    current.find((pin) => pin.issuerId === doc.issuerId && pin.instrumentId === doc.instrumentId);
  const candidates = pins.value?.availableDocuments.filter((doc) => {
    const basis = basisFor(doc);
    return !basis || (doc.stage === "executed" && doc.docId !== basis.docId);
  });
  const selected = candidates?.find((doc) => doc.docId === selectedId);

  async function pinBasis() {
    if (!selected || !pins.value) return;
    setBusy(true);
    setError("");
    const result = await notesApi
      .pinDocument(noteId, {
        doc_id: selected.docId,
        role: "current_basis",
        expected_rev: pins.value.rev,
        operation_id: crypto.randomUUID(),
        claim_id: basisFor(selected)?.claimId,
      })
      .catch((failure: unknown) => {
        setError(
          failure instanceof RequestError && failure.status === 409
            ? "This draft has changed. Refresh it before pinning a document."
            : "The current basis could not be updated.",
        );
      });
    setBusy(false);
    if (result) {
      setSelectedId("");
      onPinned(result.rev);
    }
  }

  return (
    <section className={PANEL} aria-label="Document basis">
      <h2 className="font-semibold text-text-primary">Document basis</h2>
      {!pins.value && !pins.error && <p role="status">Loading document basis…</p>}
      {pins.error && (
        <div>
          <p role="alert">The document basis could not be loaded.</p>
          <Button size="sm" color="secondary" onPress={pins.retry}>
            Retry
          </Button>
        </div>
      )}
      {pins.value && current.length === 0 && <p>No document pinned.</p>}
      {current.map((pin) => (
        <p key={pin.docId} className="break-words text-text-secondary">
          Current basis:{" "}
          <Button size="sm" color="link-color" href={pin.evidenceUrl}>
            {pin.title}
          </Button>{" "}
          ({pin.stage}){pin.claimId !== null && <> · Claim {pin.claimId}</>}
        </p>
      ))}
      {candidates && candidates.length > 0 && (
        <div className="grid max-w-md gap-2">
          <label htmlFor={fieldId}>Document to pin</label>
          <select
            id={fieldId}
            className={`min-w-0 ${FIELD}`}
            value={selectedId}
            disabled={busy}
            onChange={(change) => {
              setSelectedId(change.target.value);
            }}
          >
            <option value="">Select a document</option>
            {candidates.map((doc) => (
              <option key={doc.docId} value={doc.docId}>
                {doc.title} ({doc.stage})
              </option>
            ))}
          </select>
          <Button
            size="sm"
            color="secondary"
            className="justify-self-start"
            isDisabled={busy || !selected}
            onPress={() => void pinBasis()}
          >
            Pin current basis
          </Button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
