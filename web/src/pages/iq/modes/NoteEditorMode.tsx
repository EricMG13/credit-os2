import { AlertTriangle, Edit03 } from "@untitledui/icons";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
  type SubmitEvent,
} from "react";
import { Button } from "@/components/base/buttons/button";
import { RequestError } from "../../connected/api";
import {
  clearPendingPublish,
  editionGovernance,
  isRedactedPublicationReply,
  isRedactedReplay,
  loadPendingPublish,
  notesApi,
  savePendingPublish,
  TERMINAL_EDITION_STATUSES,
  type NoteOperationReceipt,
  type NoteReviewsResponse as ReviewSummary,
  type PendingPublishOperation,
} from "../../connected/api/notesApi";
import { useResource } from "../../connected/useResource";
import PrePublishInspector, {
  PUBLICATION_AUTHORITY_HOLD,
  formatUtcTimestamp,
  PublicationOmissions,
  PublicationTrace,
  UncheckedProseBadge,
} from "../PrePublishInspector";
import type { ClaimCheck } from "../PrePublishInspector";
import { useBoundNote } from "./useBoundNote";
import { KeptComparison } from "./CompareMatrixMode";
import EditionDistributionPanel from "./EditionDistributionPanel";
import { DocumentBasisSelector, EditionReviewPanel } from "./EditionReviewPanel";
import NoteModeFrame from "./NoteModeFrame";

export type EditorNote = Pick<
  Awaited<ReturnType<typeof notesApi.get>>,
  | "id"
  | "author_id"
  | "rev"
  | "status"
  | "title"
  | "text"
  | "mnpi_label"
  | "entries"
  | "session_id"
  | "publicationStatus"
  | "publicationReceipt"
  | "pendingOperationId"
  | "lineage"
  | "withdrawal"
  | "rights"
  | "canCreateReplacement"
  | "openReviewCount"
  | "reviewStateToken"
> & { supersedes_id?: number | null };

type Note = EditorNote;

export type Promotion = { text: string; label: Note["mnpi_label"] };

function confirmsEdition(received: Note, status: Note["status"], mnpiLabel: Note["mnpi_label"]) {
  return (
    received.status === status &&
    Number.isSafeInteger(received.id) &&
    received.id > 0 &&
    Number.isSafeInteger(received.rev) &&
    received.rev > 0 &&
    typeof received.title === "string" &&
    typeof received.text === "string" &&
    (received.mnpi_label === "private" || received.mnpi_label === mnpiLabel)
  );
}

type Props = {
  note?: Note;
  unavailable?: boolean;
  viewerId?: number;
  issuerId?: string;
  issuerNames?: Readonly<Record<string, string>>;
  claims?: readonly ClaimCheck[];
  mnpiBlocked?: boolean;
  mnpiDetail?: string;
  uncheckedProse?: boolean;
  noteWritesEnabled?: boolean;
  publishPreviewEnabled?: boolean;
  allowPublish?: boolean;
  policyHoldDisabled?: boolean;
  onNoteUpdated?: (note: Note) => void;
  onNoteRevised?: (note: Awaited<ReturnType<typeof notesApi.createDraft>>) => void;
  onNoteUnavailable?: (noteId: number) => void;
  onDirtyChange?: (dirty: boolean) => void;
  onBasisLockChange?: (locked: boolean) => void;
  onBoundNoteCreated?: (receipt: NoteOperationReceipt) => void;
  onBackToSession?: (sessionId: string, noteId: number) => void;
  onBackToPublished?: () => void;
  onSelectNote?: (noteId: number) => void;
  boundSessionId?: string | null;
  pendingPromotion?: Promotion | null;
  onPromotionApplied?: (applied: Promotion) => void;
  staleness?: { deltaBps: string; summary: string };
  onAssessImpact?: (noteId: number) => void;
  review?: { summary?: ReviewSummary; requested: boolean; error: string; onRefresh: () => void };
};

const ACTION_LABELS = {
  save: "Saving draft…",
  publish: "Publishing…",
  receipt: "Completing receipt…",
  revise: "Creating draft…",
  withdraw: "Withdrawing…",
};
type Action = keyof typeof ACTION_LABELS;
const EDITION_LABELS = {
  in_review: "In review",
  published: "Published edition",
  superseded: "Superseded edition",
  withdrawn: "Withdrawn edition",
};
const EDITION_TITLES = { ...EDITION_LABELS, draft: "Note editor", in_review: "Note editor" };
const NOTE_UNAVAILABLE = "This note is unavailable.";
const DELIVERY_WITHHELD = "Publication recorded — delivery withheld due to changed access rights.";
const EDITION_CONTENT_UNAVAILABLE =
  "Published edition — content unavailable until source records recover.";
const RECEIPT_RETRY = "Could not complete the publication receipt. Try again.";
const ALL_EDITION_STATUSES = new Set<Note["status"]>([
  "draft",
  "in_review",
  ...TERMINAL_EDITION_STATUSES,
]);

const PUBLISH_REFUSALS = {
  executed_basis_required:
    "Pin the executed document as the current basis for the bound claim before publishing.",
  provenance_mismatch:
    "The server found a cited or derived claim that disagrees with its evidence.",
  mnpi_breach:
    "The server found material non-public information the intended audience cannot read.",
  forbidden: "You do not have permission to publish this note.",
  rejected: "The server refused this revision because it did not pass the publication checks.",
  retry_preview: "Pre-publish checks could not be confirmed. Retry the checks before publishing.",
};
type PublishRefusal = keyof typeof PUBLISH_REFUSALS | "owner_decisions_pending";

const CLEARABLE_DRAFT_REFUSALS = new Set([
  "executed_basis_required",
  "owner_decisions_pending",
  "audience_not_in_grant",
  "unresolved_recipient",
  "mnpi_breach",
  "unsupported_operation",
  "unverified_snapshot",
  "provenance_mismatch",
  "ambiguous_source",
]);
const RESTRICTED_DRAFT_SAVE_REFUSALS = new Set([
  "retention_not_permitted",
  "display_not_permitted",
  "connector_restricted",
]);

function isRestrictedDraftSave(error: unknown) {
  return (
    error instanceof RequestError &&
    error.status === 422 &&
    RESTRICTED_DRAFT_SAVE_REFUSALS.has(error.message)
  );
}

function isClearableDraftRefusal(error: RequestError) {
  return (
    error.status === 400 ||
    error.status === 403 ||
    (error.status === 409 && error.message === "preview_conflict") ||
    (error.status === 422 && CLEARABLE_DRAFT_REFUSALS.has(error.message))
  );
}

function isReopenReceiptFailure(error: RequestError) {
  return (
    (error.status === 404 && error.message === "not_found") ||
    (error.status === 409 &&
      (error.message === "revision_conflict" || error.message === "operation_conflict"))
  );
}

function isDraftStatus(status: Note["status"]) {
  return status === "draft" || status === "in_review";
}

function isAuthoritativeEdition(latest: Note, current: Note) {
  return (
    latest.id === current.id &&
    ALL_EDITION_STATUSES.has(latest.status) &&
    confirmsEdition(latest, latest.status, current.mnpi_label) &&
    latest.rev >= current.rev
  );
}

function isMissingNote(error: unknown, action: Action) {
  if (!(error instanceof RequestError) || error.status !== 404) return false;
  return action === "receipt"
    ? error.message === "not_found"
    : error.message !== "route_unavailable";
}

function publishRefusal(error: unknown, live: boolean): PublishRefusal | null {
  if (!(error instanceof RequestError)) return null;
  if (
    live &&
    ((error.status === 422 && error.message === "resolver_unavailable") ||
      (error.status === 409 &&
        (error.message === "iq_unavailable" || error.message === "preview_conflict")))
  ) {
    return "retry_preview";
  }
  if (error.status === 403) return "forbidden";
  if (error.status !== 422) return null;
  if (error.message === "owner_decisions_pending" || error.message === "executed_basis_required")
    return error.message;
  return error.message === "provenance_mismatch" || error.message === "mnpi_breach"
    ? error.message
    : "rejected";
}

function actionError(error: unknown, action: Action): string {
  if (error instanceof RequestError) {
    if (action === "withdraw" && error.status === 422 && error.message === "invalid_successor") {
      return "The linked successor edition is no longer eligible. Reopen the edition to refresh its lineage.";
    }
    if (error.status === 404 || error.status === 501) {
      return "This research note action is unavailable. Try again later.";
    }
    if (error.status === 409) {
      return "This note has changed. Reopen it to load the current revision.";
    }
  }
  return "The research note action failed. Try again.";
}

function BoundNoteForm({
  issuerId,
  boundSessionId,
  onBoundNoteCreated,
}: Pick<Props, "issuerId" | "boundSessionId" | "onBoundNoteCreated">) {
  const { state, start } = useBoundNote(true, onBoundNoteCreated);
  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = new FormData(event.currentTarget).get("title");
    if (typeof title === "string" && title.trim())
      void start({ title: title.trim(), issuerId, sessionId: boundSessionId ?? undefined });
  }

  if (state === "created") return <p role="status">Your draft is ready.</p>;
  const fieldClass = "block w-full rounded-lg border border-border-control bg-surface-card p-2";
  return (
    <form className="grid gap-3 text-body text-text-primary" onSubmit={submit}>
      <label>
        Note title
        <input
          name="title"
          className={fieldClass}
          maxLength={200}
          required
          readOnly={state === "pending" || state === "failed"}
        />
      </label>
      {state === "rejected" && (
        <p role="alert">Couldn’t start the draft. Check the title or try again.</p>
      )}
      {state === "failed" && <p role="alert">Couldn’t confirm the draft. Try again.</p>}
      <Button type="submit" className="justify-self-start" isDisabled={state === "pending"}>
        {state === "failed" ? "Retry" : state === "pending" ? "Starting…" : "Start a bound note"}
      </Button>
    </form>
  );
}

function unmatchedLines(lines: readonly string[], otherLines: readonly string[]) {
  const remaining = new Map<string, number>();
  for (const line of otherLines) remaining.set(line, (remaining.get(line) ?? 0) + 1);
  return lines.filter((line) => {
    const count = remaining.get(line) ?? 0;
    if (count === 0) return true;
    remaining.set(line, count - 1);
    return false;
  });
}

function LineDifferences({ text, latest }: { text: string; latest: string }) {
  const draftLines = text.split(/\r?\n/u);
  const savedLines = latest.split(/\r?\n/u);
  const unsaved = unmatchedLines(draftLines, savedLines);
  const serverOnly = unmatchedLines(savedLines, draftLines);
  return (
    <section
      aria-label="Line differences"
      className="grid min-w-0 gap-1 rounded-md border border-warning-edge bg-surface-card p-2 text-small text-text-primary"
    >
      <p className="font-medium">Line differences</p>
      {unsaved.length + serverOnly.length > 0 ? (
        <>
          <p className="text-text-secondary">+ Unsaved edits · − Latest saved revision</p>
          <ul className="grid gap-1 whitespace-pre-wrap wrap-break-word">
            {unsaved.map((line, index) => (
              <li
                key={`unsaved-${String(index)}`}
                className="bg-pastel-green-fill text-pastel-green-ink"
              >
                {`+ ${line || "(blank line)"}`}
              </li>
            ))}
            {serverOnly.map((line, index) => (
              <li key={`saved-${String(index)}`} className="bg-warning-fill text-warning-text">
                {`− ${line || "(blank line)"}`}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>
          {text === latest
            ? "The text is identical."
            : "The same lines appear in a different order."}
        </p>
      )}
    </section>
  );
}

function DraftRecovery({
  text,
  latest,
  onLoad,
}: {
  text: string;
  latest: Note | null;
  onLoad: (note: Note) => void;
}) {
  const [compare, setCompare] = useState(false);
  const [feedback, setFeedback] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback("Unsaved edits copied.");
    } catch {
      console.warn("Could not copy unsaved research note edits");
      setFeedback("Select the unsaved text to copy it.");
    }
  }
  return (
    <section className="grid min-w-0 gap-2 rounded-lg border border-warning-edge bg-warning-fill p-3">
      <div className="flex items-start gap-2">
        <AlertTriangle aria-hidden="true" className="size-4 shrink-0 text-warning-text" />
        <p role="alert" className="text-small font-medium text-text-primary">
          This note changed while you were editing. Your edits are still here.
          {latest === null && " The latest revision couldn’t be loaded."}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" color="secondary" size="sm" onPress={() => void copy()}>
          Copy unsaved edits
        </Button>
        <Button
          type="button"
          color="secondary"
          size="sm"
          isDisabled={!latest}
          aria-expanded={compare}
          onPress={() => {
            setCompare(!compare);
          }}
        >
          Compare with latest
        </Button>
        <Button
          type="button"
          color="secondary"
          size="sm"
          className="min-h-8 min-w-8 text-warning-text before:border-warning-text/60 hover:bg-warning-fill hover:text-warning-text"
          isDisabled={!latest}
          onPress={() => {
            if (latest) onLoad(latest);
          }}
        >
          Load latest
        </Button>
      </div>
      <p role="status" className="text-small empty:hidden">
        {feedback}
      </p>
      {compare && latest && (
        <>
          <dl className="grid gap-2 text-small text-text-primary sm:grid-cols-2">
            <div className="min-w-0">
              <dt className="font-medium">Your unsaved edits</dt>
              <dd className="whitespace-pre-wrap wrap-break-word">{text}</dd>
            </div>
            <div className="min-w-0">
              <dt className="font-medium">Latest saved revision (rev {latest.rev})</dt>
              <dd className="whitespace-pre-wrap wrap-break-word">{latest.text}</dd>
            </div>
          </dl>
          <LineDifferences text={text} latest={latest.text} />
        </>
      )}
    </section>
  );
}

function matchesPendingPublication(note: Note, operation: PendingPublishOperation | null) {
  if (!operation || operation.noteId !== note.id) return false;
  if (note.status === "draft" || note.status === "in_review")
    return operation.expectedRev === note.rev;
  if (note.status !== "published") return false;
  if (note.publicationStatus === "publication_recorded_delivery_pending")
    return operation.operationId === note.pendingOperationId;
  return (
    note.publicationStatus === "published" &&
    operation.operationId === note.publicationReceipt?.trace.operationId
  );
}

const RECEIPT_PENDING = "publication_recorded_delivery_pending";
const RECEIPT_RECOVERY_COPY = {
  [RECEIPT_PENDING]: {
    title: "Publication recorded — receipt pending",
    description:
      "This edition is recorded in IQ. Readers cannot see it until delivery completes. Completing the receipt safely reuses this attempt without publishing a second edition.",
  },
  published: {
    title: "Published — confirm receipt",
    description:
      "This edition is already published. Completing the receipt safely loads the final record without publishing a second edition.",
  },
  interrupted: {
    title: "Publication confirmation interrupted",
    description:
      "Your confirmation was interrupted before a reply arrived. Completing the receipt safely checks and reuses the same attempt without publishing a second edition.",
  },
};

function ReceiptRecovery({
  status,
  operation,
  busy,
  onReplay,
}: {
  status: Note["publicationStatus"];
  operation: PendingPublishOperation | null;
  busy: boolean;
  onReplay?: () => void;
}) {
  const copy =
    RECEIPT_RECOVERY_COPY[
      status === RECEIPT_PENDING || status === "published" ? status : "interrupted"
    ];
  return (
    <>
      <p role="status" className="font-medium">
        {copy.title}
      </p>
      <p className="text-text-secondary">{copy.description}</p>
      {status === RECEIPT_PENDING && operation?.eligibleRowsOnly && (
        <p className="text-text-secondary">Requested as eligible source rows only.</p>
      )}
      {onReplay ? (
        <Button
          type="button"
          size="sm"
          color="secondary"
          className="justify-self-start"
          isDisabled={busy}
          onPress={onReplay}
        >
          Complete receipt
        </Button>
      ) : (
        <p>The original confirmation is unavailable in this tab.</p>
      )}
    </>
  );
}

function EditionPublication({
  edition,
  operation,
  busy,
  onReplay,
}: {
  edition: Note;
  operation: PendingPublishOperation | null;
  busy: boolean;
  onReplay?: () => void;
}) {
  const { publicationReceipt: receipt, publicationStatus: status, pendingOperationId } = edition;
  const withheld = status === "publication_recorded_delivery_withheld";
  const contentUnavailable = status === "published" && isRedactedReplay(edition);
  const recovering = Boolean(onReplay) || status === RECEIPT_PENDING;
  if (!withheld && !contentUnavailable && !recovering && !receipt) return null;
  return (
    <section
      aria-label="Edition publication"
      className="grid min-w-0 gap-2 rounded-lg border border-border-hairline bg-surface-card p-3 text-small text-text-primary"
    >
      {withheld ? (
        <p role="alert" className="text-error-text">
          {DELIVERY_WITHHELD}
        </p>
      ) : contentUnavailable ? (
        <p role="status" className="font-medium">
          {EDITION_CONTENT_UNAVAILABLE}
        </p>
      ) : recovering ? (
        <ReceiptRecovery
          status={status}
          operation={receipt ? null : operation}
          busy={busy}
          onReplay={onReplay}
        />
      ) : null}
      {receipt?.publishedAt && (
        <time dateTime={receipt.publishedAt} className="text-text-secondary">
          {formatUtcTimestamp(receipt.publishedAt)}
        </time>
      )}
      {receipt?.eligibleRowsOnly && <PublicationOmissions items={receipt.omittedOperations} />}
      <PublicationTrace
        trace={receipt?.trace}
        operationId={pendingOperationId ?? operation?.operationId}
      />
    </section>
  );
}

function EditionLink({
  id,
  label,
  onSelectNote,
}: {
  id: number;
  label: string;
  onSelectNote?: Props["onSelectNote"];
}) {
  const href = `/iq?mode=note&noteId=${String(id)}`;
  return (
    <a
      href={href}
      className="inline-flex min-h-8 items-center rounded-md px-2 text-small font-medium text-pastel-blue-ink underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-focus"
      onClick={
        onSelectNote
          ? (event) => {
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
              event.preventDefault();
              onSelectNote(id);
            }
          : undefined
      }
    >
      {label} #{id}
    </a>
  );
}

function EditionGovernance({
  edition,
  onSelectNote,
  draftNavigationBlocked,
  withdrawalRecord,
}: {
  edition: Note;
  onSelectNote?: Props["onSelectNote"];
  draftNavigationBlocked: boolean;
  withdrawalRecord: RefObject<HTMLElement | null>;
}) {
  const { lineage, withdrawal } = edition;
  const prior = lineage?.priorEditionId;
  const successor = lineage?.successorEditionId;
  const governanceSuccessor = withdrawal?.successorNoteId;
  const lineageSuccessor = successor === governanceSuccessor ? null : successor;
  const hasLineage = prior != null || lineageSuccessor != null;
  const blockPriorLink = edition.status === "draft" && draftNavigationBlocked;
  return (
    <>
      {hasLineage && (
        <nav aria-label="Edition lineage" className="flex flex-wrap gap-2">
          {prior != null &&
            (blockPriorLink ? (
              <div className="grid gap-1 text-small text-text-secondary">
                <span>Supersedes edition #{prior}</span>
                <span>Save or copy your edits before leaving.</span>
              </div>
            ) : (
              <EditionLink id={prior} label="Supersedes edition" onSelectNote={onSelectNote} />
            ))}
          {lineageSuccessor != null && (
            <EditionLink
              id={lineageSuccessor}
              label="Superseded by edition"
              onSelectNote={onSelectNote}
            />
          )}
        </nav>
      )}
      {withdrawal && (
        <section
          ref={withdrawalRecord}
          tabIndex={-1}
          aria-label="Withdrawal record"
          className="grid justify-items-start gap-2 rounded-lg border border-border-hairline bg-surface-subtle p-3 text-small"
        >
          <h2 className="font-medium">Withdrawal record</h2>
          <p className="max-w-[74ch] whitespace-pre-wrap wrap-anywhere">{withdrawal.reason}</p>
          <time className="text-text-secondary tabular-nums" dateTime={withdrawal.withdrawnAt}>
            {formatUtcTimestamp(withdrawal.withdrawnAt)}
          </time>
          {governanceSuccessor != null && (
            <EditionLink
              id={governanceSuccessor}
              label={
                governanceSuccessor === successor ? "Superseded by edition" : "Successor edition"
              }
              onSelectNote={onSelectNote}
            />
          )}
        </section>
      )}
    </>
  );
}

function WithdrawalControl({
  busy,
  legacy,
  successorNoteId,
  reasonInput,
  onWithdraw,
}: {
  busy: boolean;
  legacy: boolean;
  successorNoteId?: number | null;
  reasonInput: RefObject<HTMLTextAreaElement | null>;
  onWithdraw: (reason?: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [invalid, setInvalid] = useState(false);
  const reasonId = useId();
  const errorId = useId();
  const withdrawButton = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  useLayoutEffect(() => {
    if (open) reasonInput.current?.focus();
    if (!open && restoreFocus.current) {
      restoreFocus.current = false;
      withdrawButton.current?.focus();
    }
  }, [open, reasonInput]);

  function confirm(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (reason !== "" && reason.trim() === "") {
      setInvalid(true);
      reasonInput.current?.focus();
      return;
    }
    onWithdraw(reason.trim() || undefined);
  }

  if (!open)
    return (
      <Button
        ref={withdrawButton}
        type="button"
        size="sm"
        color="secondary"
        isDisabled={busy}
        onPress={() => {
          if (legacy) onWithdraw();
          else setOpen(true);
        }}
      >
        Withdraw
      </Button>
    );
  return (
    <form
      onSubmit={confirm}
      className="grid w-full max-w-xl gap-2 rounded-lg border border-border-hairline bg-surface-card p-3"
    >
      <label htmlFor={reasonId} className="text-small font-medium">
        Withdrawal reason (optional)
      </label>
      <textarea
        ref={reasonInput}
        id={reasonId}
        rows={2}
        value={reason}
        disabled={busy}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? errorId : undefined}
        className="rounded-md border border-border-control bg-surface-card p-2 text-small focus-visible:outline-2 focus-visible:outline-focus"
        onChange={(event) => {
          setReason(event.currentTarget.value);
          setInvalid(false);
        }}
      />
      {invalid && (
        <p role="alert" id={errorId} className="text-small text-error-text">
          Enter a reason or leave the field empty.
        </p>
      )}
      {successorNoteId != null && (
        <p className="text-small text-text-secondary">
          This will record published edition #{successorNoteId} as the successor.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" color="secondary" isDisabled={busy}>
          Confirm withdrawal
        </Button>
        <Button
          type="button"
          size="sm"
          color="tertiary"
          isDisabled={busy}
          onPress={() => {
            setReason("");
            setInvalid(false);
            restoreFocus.current = true;
            setOpen(false);
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

function NoteEdition({
  note,
  viewerId,
  issuerId,
  claims,
  mnpiBlocked,
  mnpiDetail,
  uncheckedProse,
  policyHoldDisabled,
  noteWritesEnabled,
  publishPreviewEnabled,
  allowPublish,
  pendingPromotion,
  onPromotionApplied,
  onNoteUpdated,
  onNoteRevised,
  onNoteUnavailable,
  onLocalUnavailable,
  issuerNames,
  onDirtyChange,
  onBasisLockChange,
  onBackToSession,
  onBackToPublished,
  onSelectNote,
  staleness,
  onAssessImpact,
  review,
}: Props & {
  note: Note;
  onLocalUnavailable: (receiptError?: string) => void;
}) {
  const [edition, setEdition] = useState<Note & { publishedAnalystOverride?: boolean }>(note);
  const [previousNote, setPreviousNote] = useState(note);
  const redacted = isRedactedReplay(edition);
  const [text, setText] = useState(note.text);
  const [handledPromotion, setHandledPromotion] = useState<Promotion | null>(null);
  const [pending, setPending] = useState<Action | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastRefusal, setRefusal] = useState<PublishRefusal | null>(null);
  const [recovery, setRecovery] = useState<{ latest: Note | null } | null>(null);
  const livePublishFlow = allowPublish !== false && publishPreviewEnabled === true;
  const [operation, setOperation] = useState(() =>
    livePublishFlow ? loadPendingPublish(note.id) : null,
  );
  useEffect(() => {
    if (
      livePublishFlow &&
      edition.publicationStatus === "publication_recorded_delivery_withheld" &&
      edition.publicationReceipt &&
      loadPendingPublish(edition.id)?.operationId === edition.publicationReceipt.trace.operationId
    ) {
      clearPendingPublish(edition.id);
    }
  }, [edition.id, edition.publicationReceipt, edition.publicationStatus, livePublishFlow]);
  const [intendedAudience, setIntendedAudience] = useState<readonly number[]>();
  const [eligibleRowsOnly, setEligibleRowsOnly] = useState(false);
  const reviewToken = review?.summary?.reviewStateToken;
  const [addressed, setAddressed] = useState({ token: reviewToken, ids: [] as readonly string[] });
  if (addressed.token !== reviewToken) setAddressed({ token: reviewToken, ids: [] });
  const [rejectedSelection, setRejectedSelection] = useState<typeof addressed>();
  const changedReview = rejectedSelection !== addressed;
  const refusal = changedReview && lastRefusal === "executed_basis_required" ? null : lastRefusal;
  const [basisSelected, setBasisSelected] = useState(false);
  const basisLock = basisSelected && edition.status === "draft";
  const writePending = pending !== null || basisLock;
  const inFlight = useRef(false);
  const revocationGeneration = useRef(0);
  useLayoutEffect(
    () => () => {
      revocationGeneration.current += 1;
    },
    [],
  );
  const publishLabel = useRef<Note["mnpi_label"] | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const withdrawalReason = useRef<HTMLTextAreaElement>(null);
  const withdrawalRecord = useRef<HTMLElement>(null);
  const [withdrawalFocus, setWithdrawalFocus] = useState<{
    target: RefObject<HTMLElement | null>;
  }>();
  useLayoutEffect(() => {
    withdrawalFocus?.target.current?.focus();
  }, [withdrawalFocus]);
  const textId = useId();
  const returnHintId = useId();
  const writesAllowed = !policyHoldDisabled || noteWritesEnabled === true;
  const pendingPublication =
    livePublishFlow && matchesPendingPublication(edition, operation) ? operation : null;
  const editable = writesAllowed && edition.status === "draft" && !pendingPublication;
  const sessionId = edition.session_id;
  const canReturn = typeof sessionId === "string" && sessionId.length > 0 && onBackToSession;
  const canPublish =
    allowPublish !== false && writesAllowed && (editable || edition.status === "in_review");
  const mnpiLabel = note.mnpi_label === "private" ? "private" : edition.mnpi_label;
  const promotionAllowed =
    editable && !(pendingPromotion?.label === "private" && mnpiLabel !== "private");
  if (pendingPromotion && pendingPromotion !== handledPromotion && pending === null) {
    setHandledPromotion(pendingPromotion);
    setError(promotionAllowed ? null : "The selection could not be added to this draft.");
    if (promotionAllowed) setText(`${text ? `${text}\n\n` : ""}${pendingPromotion.text}`);
  }
  useEffect(() => {
    if (!pendingPromotion || handledPromotion !== pendingPromotion) return;
    onPromotionApplied?.(pendingPromotion);
    if (promotionAllowed) textareaRef.current?.focus();
  }, [handledPromotion, onPromotionApplied, pendingPromotion, promotionAllowed]);
  const isDirty = text !== edition.text;
  if (note !== previousNote) {
    setPreviousNote(note);
    if (
      (!redacted || isRedactedReplay(note)) &&
      note.id === edition.id &&
      note.rev === edition.rev &&
      TERMINAL_EDITION_STATUSES.has(edition.status) &&
      TERMINAL_EDITION_STATUSES.has(note.status)
    ) {
      const author_id = note.author_id ?? edition.author_id;
      setEdition({ ...edition, ...editionGovernance(note), author_id });
    }
  }
  if (!redacted && note.id === edition.id && note.rev > edition.rev && pending === null) {
    if (!isDirty) {
      setEdition(note);
      setText(note.text);
      setRecovery(null);
    } else if (recovery?.latest !== note && (recovery?.latest?.rev ?? 0) < note.rev) {
      setRecovery({ latest: note });
    }
  }
  const changed = isDirty || mnpiLabel !== edition.mnpi_label;
  const dirty = changed || Boolean(recovery);
  const canCheckPublication =
    livePublishFlow && canPublish && !dirty && !pendingPublication && refusal !== "retry_preview";
  const authorOnlyViewer =
    edition.status === "draft" && mnpiLabel === "public" && intendedAudience === undefined
      ? viewerId
      : undefined;
  const { id: editionId, rev: editionRev } = edition;
  const previewInput = useMemo(
    () =>
      canCheckPublication
        ? { rev: editionRev, intendedAudience, eligibleRowsOnly, authorOnlyViewer }
        : null,
    [canCheckPublication, editionRev, intendedAudience, eligibleRowsOnly, authorOnlyViewer],
  );
  const previewResource = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (!previewInput) return null;
        try {
          const reply = await notesApi.publishPreview(editionId, previewInput, signal);
          return { input: previewInput, reply };
        } catch (failure) {
          if (
            previewInput.authorOnlyViewer !== undefined &&
            failure instanceof RequestError &&
            failure.status === 404
          ) {
            return { input: previewInput, reply: undefined };
          }
          throw failure;
        }
      },
      [editionId, previewInput],
    ),
    { keepPreviousValue: true },
  );
  const [previewBeforeRetry, setPreviewBeforeRetry] = useState<typeof previewResource.value>();
  const lastPreview = previewResource.value;
  // Keep the controls visible while only the current request can supply a publish digest.
  const currentPreview =
    lastPreview && lastPreview.input === previewInput && lastPreview !== previewBeforeRetry
      ? lastPreview
      : undefined;
  const preview = currentPreview?.reply;
  const broadPreviewRefused = currentPreview !== undefined && preview === undefined;
  const previewFailed = broadPreviewRefused || Boolean(previewResource.error);
  const displayedPreview = lastPreview?.input.rev === editionRev ? lastPreview : undefined;
  const checkingPreview = canCheckPublication && !preview && !previewFailed;
  const evidenceUnavailable = preview?.resolverStatus === "unavailable";

  function changePreviewAudience(audience: readonly number[]) {
    setIntendedAudience(audience);
    setRefusal(null);
  }

  function retryPreview() {
    setRefusal(null);
    setPreviewBeforeRetry(lastPreview);
    previewResource.retry();
  }

  const draftNavigationBlocked = dirty || writePending;
  const blockCleanChat = dirty || basisLock || (pending !== null && pending !== "receipt");
  useLayoutEffect(() => {
    onDirtyChange?.(blockCleanChat);
  }, [blockCleanChat, onDirtyChange]);
  useLayoutEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);
  useLayoutEffect(() => {
    onBasisLockChange?.(basisLock);
    return onBasisLockChange?.bind(undefined, false);
  }, [basisLock, onBasisLockChange]);
  const hasProseFigures = uncheckedProse || /\p{Decimal_Number}/u.test(text);
  const currentClaims = livePublishFlow
    ? preview?.claims
    : edition.id === note.id && edition.rev === note.rev
      ? claims
      : undefined;
  const hasAnalystOverride = currentClaims?.some((claim) => claim.kind === "Analyst") ?? false;
  const showUnchecked = hasProseFigures || hasAnalystOverride || edition.publishedAnalystOverride;
  const publishedAnalystOverride = showUnchecked || preview?.uncheckedProse;
  const mismatches =
    currentClaims?.filter((claim) => claim.kind !== "Analyst" && claim.status === "mismatch") ?? [];
  const clientAllowsPublish =
    canPublish && !policyHoldDisabled && !mnpiBlocked && mismatches.length === 0;
  const deltaBps = staleness?.deltaBps;
  const signedDelta = deltaBps && (/^[+-]/.test(deltaBps) ? deltaBps : `+${deltaBps}`);

  // A save can finish after an entitlement update or after the analyst leaves this note.
  useLayoutEffect(() => {
    publishLabel.current = clientAllowsPublish ? mnpiLabel : null;
    return () => {
      publishLabel.current = null;
    };
  }, [clientAllowsPublish, mnpiLabel]);

  function markEditionUnavailable(receiptError?: string) {
    revocationGeneration.current += 1;
    onLocalUnavailable(receiptError);
    onNoteUnavailable?.(edition.id);
  }

  function reportEditionUnavailable(generation: number, receiptError?: string) {
    if (generation === revocationGeneration.current) markEditionUnavailable(receiptError);
    else onNoteUnavailable?.(edition.id);
  }

  async function act(action: Action, run: (generation: number) => Promise<unknown>) {
    if (inFlight.current || writePending || !writesAllowed) return;
    const generation = revocationGeneration.current;
    inFlight.current = true;
    setError(null);
    setPending(action);
    try {
      await run(generation);
    } catch (failure) {
      if (isMissingNote(failure, action)) {
        reportEditionUnavailable(generation, action === "receipt" ? NOTE_UNAVAILABLE : undefined);
        return;
      }
      if (generation !== revocationGeneration.current) return;
      if (action === "receipt") {
        setError(RECEIPT_RETRY);
        return;
      }
      const blocked = action === "publish" ? publishRefusal(failure, livePublishFlow) : null;
      if (blocked !== null) {
        if (blocked === "executed_basis_required") setRejectedSelection(addressed);
        setRefusal(blocked);
      } else {
        console.warn("Research note action failed", failure);
        setError(actionError(failure, action));
        if (action === "withdraw") setWithdrawalFocus({ target: withdrawalReason });
      }
    } finally {
      if (generation === revocationGeneration.current) {
        inFlight.current = false;
        setPending(null);
      }
    }
  }

  async function saveDraft(generation: number) {
    setRecovery(null);
    const saved = await notesApi
      .saveDraft(edition.id, {
        rev: edition.rev,
        title: edition.title,
        text,
        mnpi_label: mnpiLabel,
      })
      .catch(async (failure: unknown) => {
        // The legacy publish flow can also save a dirty draft before submitting publication.
        if (isRestrictedDraftSave(failure)) {
          reportEditionUnavailable(generation);
          return null;
        }
        if (failure instanceof RequestError && failure.status === 404) throw failure;
        if (generation !== revocationGeneration.current) return null;
        if (
          !(failure instanceof RequestError) ||
          failure.status !== 409 ||
          failure.message !== "revision_conflict"
        ) {
          throw failure;
        }
        try {
          const latest = await notesApi.get(edition.id);
          if (generation !== revocationGeneration.current) return null;
          if (
            latest.id !== edition.id ||
            !Number.isSafeInteger(latest.rev) ||
            latest.rev < edition.rev
          ) {
            throw new Error("The service did not confirm the latest research note revision.");
          }
          setRecovery({ latest });
        } catch (readFailure) {
          if (readFailure instanceof RequestError && readFailure.status === 404) throw readFailure;
          if (generation !== revocationGeneration.current) return null;
          console.warn(
            "Could not read latest research note revision",
            readFailure instanceof RequestError ? readFailure.status : undefined,
          );
          setRecovery({ latest: null });
        }
        return null;
      });
    if (saved === null || generation !== revocationGeneration.current) return null;
    if (
      !confirmsEdition(saved, "draft", mnpiLabel) ||
      saved.id !== edition.id ||
      saved.rev <= edition.rev
    ) {
      throw new Error("The service did not confirm an updated draft.");
    }
    setEdition(saved);
    setText(saved.text);
    setRecovery(null);
    setRefusal((current) => (current === "forbidden" ? current : null));
    onNoteUpdated?.(saved);
    return saved;
  }

  async function publish(generation: number) {
    const current = editable && changed ? await saveDraft(generation) : edition;
    const requiredLabel = publishLabel.current;
    if (current === null || requiredLabel === null) return;
    if (requiredLabel === "private" && current.mnpi_label !== "private") {
      setError("The note’s access level changed. Save or reopen it before publishing.");
      return;
    }
    const published = await notesApi.publish(current.id, current.rev);
    if (generation !== revocationGeneration.current) return;
    if (
      !confirmsEdition(published, "published", current.mnpi_label) ||
      published.id !== current.id ||
      published.rev <= current.rev
    ) {
      throw new Error("The service did not confirm publication.");
    }
    // Carry only the advisory badge onto the confirmed edition, where claim checks are stale.
    setEdition({
      ...published,
      publishedAnalystOverride:
        hasAnalystOverride && current === edition && published.text === current.text,
    });
    setText(published.text);
    onNoteUpdated?.(published);
  }

  function clearOperation(input: PendingPublishOperation) {
    if (loadPendingPublish(input.noteId)?.operationId === input.operationId) {
      clearPendingPublish(input.noteId);
    }
    setOperation(null);
  }

  function adoptEdition(latest: Note) {
    setEdition(latest);
    setText(latest.text);
    setRecovery(null);
    onNoteUpdated?.(latest);
  }

  async function resolveDraftRefusal(
    generation: number,
    input: PendingPublishOperation,
    failure: RequestError,
  ) {
    let latest: Note | undefined;
    let readStatus: number | undefined;
    try {
      latest = await notesApi.get(edition.id);
    } catch (readFailure) {
      readStatus = readFailure instanceof RequestError ? readFailure.status : undefined;
    }
    if (generation !== revocationGeneration.current) return;
    if (!latest || !isAuthoritativeEdition(latest, edition)) {
      console.warn("Could not verify publication status before clearing recovery", readStatus);
      setError(RECEIPT_RETRY);
      return;
    }
    if (
      isDraftStatus(latest.status) &&
      latest.publicationStatus == null &&
      !latest.pendingOperationId
    ) {
      clearOperation(input);
      if (latest.rev > edition.rev) adoptEdition(latest);
      setError(
        failure.status === 403
          ? PUBLISH_REFUSALS.forbidden
          : failure.message === "executed_basis_required"
            ? PUBLISH_REFUSALS.executed_basis_required
            : "Publication was refused. Review the refreshed pre-publish checks.",
      );
      return;
    }
    adoptEdition(latest);
    const terminalWithheld =
      latest.publicationStatus === "publication_recorded_delivery_withheld" &&
      latest.publicationReceipt?.trace.operationId === input.operationId;
    if (terminalWithheld) clearOperation(input);
    else setError(RECEIPT_RETRY);
  }

  async function resolveReceiptFailure(
    generation: number,
    input: PendingPublishOperation,
    failure: unknown,
  ): Promise<boolean> {
    if (generation !== revocationGeneration.current) return true;
    if (failure instanceof RequestError) {
      if (isReopenReceiptFailure(failure)) {
        clearOperation(input);
        if (failure.status === 404) return false;
        setError(
          "The publication receipt could not be completed. Reopen the note to check its current edition.",
        );
        return true;
      }
      if (isDraftStatus(edition.status) && isClearableDraftRefusal(failure)) {
        await resolveDraftRefusal(generation, input, failure);
        return true;
      }
    }
    setError(RECEIPT_RETRY);
    return true;
  }

  function redactEdition(
    status: Note["status"],
    publicationStatus: "published" | "publication_recorded_delivery_withheld",
    input: PendingPublishOperation,
  ) {
    if (!TERMINAL_EDITION_STATUSES.has(status)) {
      throw new Error("The service did not confirm the expected publication.");
    }
    clearOperation(input);
    const redacted: Note = {
      id: edition.id,
      rev: edition.rev,
      status,
      title: "",
      text: "",
      mnpi_label: mnpiLabel,
      entries: [],
      session_id: null,
      supersedes_id: null,
      publicationStatus,
      pendingOperationId: null,
      publicationReceipt: null,
    };
    setRefusal(null);
    adoptEdition(redacted);
  }

  async function handlePublicationFailure(
    generation: number,
    input: PendingPublishOperation,
    isRecovery: boolean,
    failure: unknown,
  ) {
    if (isRecovery) {
      if (await resolveReceiptFailure(generation, input, failure)) return;
    } else if (
      generation === revocationGeneration.current &&
      failure instanceof RequestError &&
      [400, 403, 404, 409, 422].includes(failure.status)
    ) {
      clearOperation(input);
    }
    throw failure;
  }

  async function submitPublication(
    generation: number,
    input: PendingPublishOperation,
    isRecovery = false,
  ) {
    try {
      const published = await notesApi.publish(input.noteId, input.expectedRev, input);
      if (generation !== revocationGeneration.current) return;
      if (isRedactedPublicationReply(published)) {
        if (published.id !== input.noteId)
          throw new Error("The service returned a different edition.");
        redactEdition(published.status, published.publicationStatus, input);
        return;
      }
      const status = published.publicationStatus;
      const receiptPending = status === "publication_recorded_delivery_pending";
      const confirmedOperation = receiptPending
        ? published.pendingOperationId
        : status === "published"
          ? published.publicationReceipt?.trace.operationId
          : null;
      if (
        !confirmsEdition(published, "published", edition.mnpi_label) ||
        published.id !== input.noteId ||
        published.rev <= input.expectedRev ||
        confirmedOperation !== input.operationId
      ) {
        throw new Error("The service did not confirm the expected publication.");
      }
      if (!receiptPending) clearOperation(input);
      setEdition({ ...published, publishedAnalystOverride });
      setText(published.text);
      onNoteUpdated?.(published);
    } catch (failure) {
      await handlePublicationFailure(generation, input, isRecovery, failure);
    }
  }

  async function publishLive(generation: number) {
    if (
      dirty ||
      !preview?.eligible ||
      !preview.previewDigest ||
      preview.authorityState !== "d04a_controlled_proof"
    )
      return;
    const input: PendingPublishOperation = {
      noteId: edition.id,
      operationId: crypto.randomUUID(),
      expectedRev: edition.rev,
      intendedAudience: preview.intendedAudience,
      eligibleRowsOnly,
      previewDigest: preview.previewDigest,
      addressedEventIds: addressed.ids.length ? [...addressed.ids] : undefined,
    };
    if (!savePendingPublish(input)) {
      setError("Publication needs session storage to recover a receipt. Enable it and try again.");
      return;
    }
    setOperation(input);
    await submitPublication(generation, input);
  }

  const successorNoteId =
    edition.lineage?.successorEditionStatus === "published"
      ? (edition.lineage.successorEditionId ?? undefined)
      : undefined;

  async function withdraw(generation: number, reason?: string) {
    const withdrawn = await notesApi.withdraw(edition.id, edition.rev, { reason, successorNoteId });
    if (generation !== revocationGeneration.current) return;
    if (withdrawn.status === "withdrawn" && Object.keys(withdrawn).length === 1) {
      markEditionUnavailable();
      return;
    }
    if (!confirmsEdition(withdrawn, "withdrawn", mnpiLabel) || withdrawn.id !== edition.id) {
      throw new Error("The service did not confirm withdrawal.");
    }
    setEdition(withdrawn);
    setText(withdrawn.text);
    if (withdrawn.withdrawal) setWithdrawalFocus({ target: withdrawalRecord });
    onNoteUpdated?.(withdrawn);
  }

  async function revise(generation: number, content?: Pick<Note, "title" | "text">) {
    const draft = await notesApi.createDraft({
      issuer_id: issuerId,
      title: content?.title ?? edition.title,
      text: content?.text ?? edition.text,
      mnpi_label: mnpiLabel,
      supersedes_id: edition.id,
    });
    if (generation !== revocationGeneration.current) return;
    if (
      !confirmsEdition(draft, "draft", mnpiLabel) ||
      draft.id === edition.id ||
      draft.supersedes_id !== edition.id
    ) {
      throw new Error("The service did not confirm a linked draft.");
    }
    setEdition(draft);
    setText(draft.text);
    setIntendedAudience(undefined);
    setEligibleRowsOnly(false);
    onNoteRevised?.(draft);
  }

  const deliveryWithheld = edition.publicationStatus === "publication_recorded_delivery_withheld";
  const showPublication =
    edition.status === "published" ||
    redacted ||
    deliveryWithheld ||
    (pending !== "publish" && pendingPublication !== null);
  const inReceiptRecovery =
    pendingPublication !== null ||
    edition.publicationStatus === "publication_recorded_delivery_pending" ||
    deliveryWithheld ||
    redacted;
  const authorId = edition.author_id ?? edition.publicationReceipt?.authorId;
  const isAuthor = viewerId != null && viewerId === authorId;
  const activeReview = !redacted && edition.id === note.id ? review : undefined;
  const addressedReviews =
    edition.status === "draft" && isAuthor ? activeReview?.summary?.openItems : [];
  const legacy = edition.rights === undefined && edition.lineage === undefined;
  const canManage =
    writesAllowed &&
    !inReceiptRecovery &&
    (isAuthor || (legacy && (viewerId == null || authorId == null)));
  const canRevise =
    canManage && edition.status === "published" && Boolean(issuerId || noteWritesEnabled);
  const replaceAllowed = writesAllowed && isAuthor && edition.canCreateReplacement === true;
  const canReplace = replaceAllowed && (deliveryWithheld || edition.status === "withdrawn");
  const canWithdraw =
    canManage &&
    noteWritesEnabled &&
    (edition.status === "published" || edition.status === "superseded");
  const distributionRights =
    edition.status === "published" && edition.publicationStatus === "published"
      ? edition.rights
      : undefined;

  const content = (
    <div className="grid min-w-0 gap-4">
      {onBackToPublished && TERMINAL_EDITION_STATUSES.has(edition.status) && (
        <a
          href="/iq?mode=published"
          className="inline-flex min-h-8 items-center justify-self-start rounded-md px-2 text-small font-medium text-pastel-blue-ink underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-focus"
          onClick={(event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            onBackToPublished();
          }}
        >
          Back to Published notes
        </a>
      )}
      {edition.status === "draft" && ((editable && policyHoldDisabled) || canReturn) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          {editable && (
            <span className="inline-flex items-center gap-1.5 text-small text-text-secondary">
              <Edit03 aria-hidden="true" className="size-4" />
              Editing draft
            </span>
          )}
          {canReturn && (
            <div className="grid justify-items-end gap-1">
              <Button
                type="button"
                size="sm"
                color="secondary"
                isDisabled={draftNavigationBlocked}
                aria-describedby={dirty ? returnHintId : undefined}
                onPress={() => {
                  onBackToSession(sessionId, edition.id);
                }}
              >
                Back to session
              </Button>
              {dirty && (
                <span id={returnHintId} className="text-caption text-text-secondary">
                  Save or copy your edits before returning.
                </span>
              )}
            </div>
          )}
        </div>
      )}
      {!review && !redacted && staleness && signedDelta && edition.id === note.id && (
        <section className="grid gap-2 rounded-lg border border-border-hairline bg-surface-subtle p-3">
          <h2 className="text-body font-medium text-text-primary tabular-nums">
            Review suggested ({signedDelta} bps)
          </h2>
          <p className="max-w-[74ch] text-small text-text-secondary">{staleness.summary}</p>
          <div>
            <Button
              type="button"
              size="sm"
              color="secondary"
              className="min-h-8 min-w-8"
              isDisabled={!onAssessImpact || pending !== null}
              onPress={() => {
                onAssessImpact?.(edition.id);
              }}
            >
              Assess impact in note
            </Button>
          </div>
        </section>
      )}
      {showPublication && (
        <EditionPublication
          edition={edition}
          operation={pendingPublication}
          busy={pending !== null}
          onReplay={
            pendingPublication && writesAllowed
              ? () => {
                  void act("receipt", (generation) =>
                    submitPublication(generation, pendingPublication, true),
                  );
                }
              : undefined
          }
        />
      )}
      {!showPublication && edition.status === "in_review" && (
        <p className="text-small font-medium text-text-secondary">{EDITION_LABELS.in_review}</p>
      )}
      {!redacted &&
        (showPublication || edition.status !== "draft") &&
        !canPublish &&
        showUnchecked && <UncheckedProseBadge />}
      <EditionGovernance
        edition={edition}
        onSelectNote={onSelectNote}
        draftNavigationBlocked={draftNavigationBlocked}
        withdrawalRecord={withdrawalRecord}
      />
      {editable && isAuthor && noteWritesEnabled === true && pending === null && (
        <div
          onChangeCapture={({ target }) => {
            if (target instanceof HTMLSelectElement) setBasisSelected(target.value !== "");
          }}
        >
          <DocumentBasisSelector
            noteId={edition.id}
            rev={edition.rev}
            canEdit
            onPinned={(rev) => {
              setBasisSelected(false);
              if (rev <= edition.rev) return;
              const pinned = { ...edition, rev };
              setEdition(pinned);
              setRefusal(null);
              setError(null);
              onNoteUpdated?.(pinned);
            }}
          />
          {basisSelected && <p>Pin the selected document or clear the selection.</p>}
        </div>
      )}
      {activeReview && onAssessImpact && (
        <Button
          size="sm"
          color="secondary"
          aria-disabled={activeReview.requested || undefined}
          onPress={activeReview.requested ? undefined : onAssessImpact.bind(undefined, edition.id)}
        >
          {edition.status === "draft" ? "Choose addressed reviews" : "Assess impact in note"}
        </Button>
      )}
      {activeReview?.requested && activeReview.error && (
        <div role="alert">
          <p>Edition reviews could not be loaded.</p>
          <Button size="sm" color="secondary" onPress={activeReview.onRefresh}>
            Retry reviews
          </Button>
        </div>
      )}
      {activeReview?.requested && !activeReview.summary && !activeReview.error && (
        <p role="status">Loading edition reviews…</p>
      )}
      {activeReview?.summary &&
        edition.status !== "draft" &&
        activeReview.summary.noteId === edition.id && (
          <EditionReviewPanel
            key={reviewToken}
            summary={activeReview.summary}
            successorNoteId={successorNoteId}
            onStartRevision={(event) => {
              if (canManage && isAuthor && event.canRevise) void act("revise", revise);
            }}
            onDisposition={activeReview.onRefresh}
          />
        )}
      {!!addressedReviews?.length && (
        <fieldset className="grid gap-2 text-small">
          <legend className="font-medium">Reviews addressed by this edition</legend>
          {addressedReviews.map(({ eventId, reasonSummary }) => (
            <label key={eventId} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={addressed.ids.includes(eventId)}
                onChange={({ currentTarget: { checked } }) => {
                  setAddressed(({ ids, token }) => ({
                    token,
                    ids: checked ? [...ids, eventId] : ids.filter((id) => id !== eventId),
                  }));
                }}
              />
              {reasonSummary}
            </label>
          ))}
        </fieldset>
      )}
      {edition.status === "draft" && (editable || !edition.entries?.length) ? (
        <div className="grid gap-2">
          <label htmlFor={textId} className="text-small font-medium text-text-primary">
            Note text
          </label>
          <textarea
            ref={textareaRef}
            id={textId}
            name="text"
            rows={8}
            value={text}
            readOnly={!editable || pending !== null || inReceiptRecovery}
            onChange={(event) => {
              if (editable) setText(event.currentTarget.value);
            }}
            className="min-h-8 min-w-8 resize-y rounded-lg border border-border-control bg-surface-card p-3 text-body text-text-primary focus-visible:outline-2 focus-visible:outline-focus"
          />
          {editable && (
            <div>
              <Button
                type="button"
                size="sm"
                color="secondary"
                className="min-h-8 min-w-8"
                isDisabled={!changed || text.trim() === "" || writePending || inReceiptRecovery}
                onPress={() => {
                  void act("save", saveDraft);
                }}
              >
                Save draft
              </Button>
            </div>
          )}
        </div>
      ) : (
        !redacted &&
        (!deliveryWithheld || edition.text) && (
          <p className="max-w-[74ch] whitespace-pre-wrap wrap-break-word text-body text-text-primary">
            {edition.text}
          </p>
        )
      )}
      {(canRevise || canWithdraw) && (
        <div className="flex flex-wrap gap-2">
          {canRevise && (
            <Button
              type="button"
              size="sm"
              color="secondary"
              className="min-h-8 min-w-8"
              isDisabled={pending !== null}
              onPress={() => {
                void act("revise", revise);
              }}
            >
              Create new draft revision
            </Button>
          )}
          {canWithdraw && (
            <WithdrawalControl
              busy={pending !== null}
              legacy={legacy}
              successorNoteId={successorNoteId}
              reasonInput={withdrawalReason}
              onWithdraw={(reason) => {
                void act("withdraw", (generation) => withdraw(generation, reason));
              }}
            />
          )}
        </div>
      )}
      {canReplace && (
        <form
          className="grid gap-2 text-small"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const rawTitle = data.get("title");
            const rawText = data.get("text");
            const title = typeof rawTitle === "string" ? rawTitle.trim() : "";
            const text = typeof rawText === "string" ? rawText.trim() : "";
            if (title && text)
              void act("revise", (generation) => revise(generation, { title, text }));
            else setError("Enter a title and text for the replacement draft.");
          }}
        >
          <label className="grid gap-1">
            Replacement title
            <input name="title" required maxLength={200} className="rounded-md border p-2" />
          </label>
          <label className="grid gap-1">
            Replacement text
            <textarea name="text" required maxLength={20000} className="rounded-md border p-2" />
          </label>
          <Button type="submit" size="sm" color="secondary" isDisabled={pending !== null}>
            Create replacement draft
          </Button>
        </form>
      )}
      {pending && (
        <p role="status" className="text-small text-text-secondary">
          {ACTION_LABELS[pending]}
        </p>
      )}
      {recovery && (
        <DraftRecovery
          text={text}
          latest={recovery.latest}
          onLoad={(latest) => {
            textareaRef.current?.focus();
            onNoteUpdated?.(latest);
            setEdition(latest);
            setText(latest.text);
            setRecovery(null);
            setRefusal((current) => (current === "forbidden" ? current : null));
          }}
        />
      )}
      {!!edition.entries?.length && (
        <section className="grid min-w-0 gap-2 rounded-lg border border-border-hairline p-3">
          <h3 className="text-small font-medium text-text-primary">Kept passages</h3>
          <ul aria-label="Kept passages" className="grid gap-2">
            {edition.entries.map((entry) => {
              const attachment = entry.typedResult ?? entry.typed_result;
              return (
                <li key={entry.id} className="grid min-w-0 justify-items-start gap-1">
                  {attachment ? (
                    <KeptComparison attachment={attachment} issuerNames={issuerNames} />
                  ) : (
                    <>
                      <UncheckedProseBadge />
                      <p className="min-w-0 whitespace-pre-wrap wrap-break-word">{entry.body}</p>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
      {distributionRights && (
        <EditionDistributionPanel
          key={edition.id}
          edition={edition}
          rights={distributionRights}
          isAuthor={isAuthor && writesAllowed}
          onUnavailable={() => {
            markEditionUnavailable();
          }}
        />
      )}
      {error && (
        <p role="alert" className="max-w-[74ch] text-small text-error-text">
          {error}
        </p>
      )}
      {canPublish && !inReceiptRecovery && (
        <PrePublishInspector
          noteId={edition.id}
          claims={currentClaims}
          mismatches={mismatches}
          mnpiBlocked={mnpiBlocked}
          mnpiDetail={mnpiDetail}
          uncheckedProse={preview?.uncheckedProse ?? hasProseFigures}
          serverBlock={
            refusal === "owner_decisions_pending"
              ? livePublishFlow
                ? PUBLICATION_AUTHORITY_HOLD
                : null
              : refusal
                ? PUBLISH_REFUSALS[refusal]
                : preview?.blockingReasons
                    .filter(
                      ({ code }) =>
                        code !== "owner_decisions_pending" &&
                        code !== "unsupported_operation" &&
                        code !== "unresolved_recipient" &&
                        !(code === "resolver_unavailable" && evidenceUnavailable),
                    )
                    .map(({ message }) => message)
                    .join(" ") || null
          }
          announcePolicyHold={refusal === "owner_decisions_pending"}
          policyHoldDisabled={policyHoldDisabled}
          canPublish={text.trim() !== ""}
          busy={writePending || (!livePublishFlow && refusal === "owner_decisions_pending")}
          live={
            livePublishFlow
              ? {
                  reply: displayedPreview?.reply,
                  changed: dirty,
                  checking: checkingPreview,
                  failed: previewFailed,
                  retryable: refusal === "retry_preview",
                  eligibleRowsOnly: displayedPreview?.input.eligibleRowsOnly ?? eligibleRowsOnly,
                  onAudienceChange: changePreviewAudience,
                  onPreviewAuthorOnly:
                    broadPreviewRefused && authorOnlyViewer !== undefined
                      ? () => {
                          changePreviewAudience([authorOnlyViewer]);
                        }
                      : undefined,
                  onRowsOnlyChange: (rowsOnly) => {
                    setEligibleRowsOnly(rowsOnly);
                    setRefusal(null);
                  },
                  onRetry: retryPreview,
                }
              : undefined
          }
          onPublish={() => {
            void act("publish", livePublishFlow ? publishLive : publish);
          }}
        />
      )}
    </div>
  );
  return (
    <NoteModeFrame
      title={EDITION_TITLES[edition.status]}
      description={deliveryWithheld && !edition.title ? "Delivery withheld" : edition.title}
    >
      {content}
    </NoteModeFrame>
  );
}

export default function NoteEditorMode(props: Props = {}) {
  const { note, noteWritesEnabled, unavailable } = props;
  const focusUnavailable = useCallback((target: HTMLParagraphElement | null) => {
    target?.focus();
  }, []);
  const [unavailableEdition, setUnavailableEdition] = useState<{
    id: number;
    receiptError?: string;
  }>();
  if (unavailable || (note && unavailableEdition?.id === note.id)) {
    const role = unavailable || unavailableEdition?.receiptError ? "alert" : "status";
    return (
      <p ref={focusUnavailable} role={role} tabIndex={-1} className="p-5">
        {NOTE_UNAVAILABLE}
      </p>
    );
  }
  if (note) {
    return (
      <NoteEdition
        key={note.id}
        {...props}
        note={note}
        onLocalUnavailable={(receiptError) => {
          setUnavailableEdition({ id: note.id, receiptError });
        }}
      />
    );
  }
  const description =
    noteWritesEnabled === true
      ? "Create a private draft with a linked conversation."
      : "Drafting and editing research notes are unavailable in this view.";
  return (
    <NoteModeFrame title="Note editor" description={description}>
      {noteWritesEnabled === true && <BoundNoteForm {...props} />}
    </NoteModeFrame>
  );
}
