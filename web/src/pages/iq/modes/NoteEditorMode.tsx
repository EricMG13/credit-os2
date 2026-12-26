import { useEffect, useId, useLayoutEffect, useRef, useState, type SubmitEvent } from "react";
import { Button } from "@/components/base/buttons/button";
import { RequestError } from "../../connected/api";
import {
  notesApi,
  type NoteOperationReceipt,
  type StartBoundNoteInput,
} from "../../connected/api/notesApi";
import PrePublishInspector, { UncheckedProseBadge } from "../PrePublishInspector";
import type { ClaimCheck } from "../PrePublishInspector";
import NoteModeFrame from "./NoteModeFrame";

type Note = Pick<
  Awaited<ReturnType<typeof notesApi.get>>,
  "id" | "rev" | "status" | "title" | "text" | "mnpi_label" | "entries"
>;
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
  issuerId?: string;
  claims?: readonly ClaimCheck[];
  mnpiBlocked?: boolean;
  mnpiDetail?: string;
  uncheckedProse?: boolean;
  noteWritesEnabled?: boolean;
  onBoundNoteCreated?: (receipt: NoteOperationReceipt) => void;
  boundSessionId?: string | null;
  pendingPromotion?: Promotion | null;
  onPromotionApplied?: (applied: Promotion) => void;
  staleness?: { deltaBps: string; summary: string };
  onAssessImpact?: (noteId: number) => void;
};

const ACTION_LABELS = {
  save: "Saving draft…",
  publish: "Publishing…",
  revise: "Creating draft…",
};
type Action = keyof typeof ACTION_LABELS;
const EDITION_LABELS = {
  in_review: "In review",
  published: "Published edition",
  superseded: "Superseded edition",
  withdrawn: "Withdrawn edition",
};
const PUBLISH_REFUSALS = {
  provenance_mismatch:
    "The server found a cited or derived claim that disagrees with its evidence.",
  mnpi_breach:
    "The server found material non-public information the intended audience cannot read.",
  forbidden: "You do not have permission to publish this note.",
  rejected: "The server refused this revision because it did not pass the publication checks.",
};
type PublishRefusal = keyof typeof PUBLISH_REFUSALS | "owner_decisions_pending";

function publishRefusal(error: unknown): PublishRefusal | null {
  if (!(error instanceof RequestError)) return null;
  if (error.status === 403) return "forbidden";
  if (error.status !== 422) return null;
  if (error.message === "owner_decisions_pending") return error.message;
  return error.message === "provenance_mismatch" || error.message === "mnpi_breach"
    ? error.message
    : "rejected";
}

function actionError(error: unknown): string {
  if (error instanceof RequestError) {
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
  const attempt = useRef<StartBoundNoteInput | null>(null);
  const inFlight = useRef(false);
  const active = useRef(false);
  const [state, setState] = useState<"ready" | "pending" | "failed" | "created">("ready");
  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  async function start(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    const fields = new FormData(event.currentTarget);
    const title = fields.get("title");
    const text = fields.get("text");
    if (typeof title !== "string" || !title.trim()) return;
    const input = (attempt.current ??= {
      operationId: crypto.randomUUID(),
      title: title.trim(),
      text: typeof text === "string" && text ? text : undefined,
      issuerId,
      sessionId: boundSessionId ?? undefined,
    });
    inFlight.current = true;
    setState("pending");
    let receipt: NoteOperationReceipt;
    try {
      receipt = await notesApi.startBoundNote(input);
      if (
        !receipt.sessionId ||
        (input.sessionId !== undefined && input.sessionId !== receipt.sessionId)
      ) {
        throw new Error("The service did not confirm a bound conversation.");
      }
    } catch (failure) {
      console.warn(
        "Bound research note could not be confirmed",
        failure instanceof RequestError ? failure.status : undefined,
      );
      inFlight.current = false;
      if (active.current) setState("failed");
      return;
    }
    if (!active.current) return;
    setState("created");
    onBoundNoteCreated?.(receipt);
  }

  if (state === "created") return <p role="status">Your draft is ready.</p>;
  const fieldClass = "block w-full rounded-lg border border-border-control bg-surface-card p-2";
  return (
    <form
      className="grid gap-3 text-body text-text-primary"
      onSubmit={(event) => void start(event)}
    >
      <label>
        Note title
        <input
          name="title"
          className={fieldClass}
          maxLength={200}
          required
          readOnly={state !== "ready"}
        />
      </label>
      <label>
        Draft text (optional)
        <textarea
          name="text"
          className={fieldClass}
          rows={4}
          maxLength={20_000}
          readOnly={state !== "ready"}
        />
      </label>
      {state === "failed" && <p role="alert">Couldn’t confirm the draft. Try again.</p>}
      <Button type="submit" className="justify-self-start" isDisabled={state === "pending"}>
        {state === "failed" ? "Retry" : state === "pending" ? "Starting…" : "Start a bound note"}
      </Button>
    </form>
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
    <section className="grid gap-2 rounded-lg border border-border-hairline bg-surface-subtle p-3">
      <p role="alert" className="text-small text-text-primary">
        This note changed while you were editing. Your edits are still here.
        {latest === null && " The latest revision couldn’t be loaded."}
      </p>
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
      )}
    </section>
  );
}

function NoteEdition({
  note,
  issuerId,
  claims,
  mnpiBlocked,
  mnpiDetail,
  uncheckedProse,
  pendingPromotion,
  onPromotionApplied,
  staleness,
  onAssessImpact,
}: Props & { note: Note }) {
  const [edition, setEdition] = useState<Note & { publishedAnalystOverride?: boolean }>(note);
  const [text, setText] = useState(note.text);
  const [handledPromotion, setHandledPromotion] = useState<Promotion | null>(null);
  const [pending, setPending] = useState<Action | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<PublishRefusal | null>(null);
  const [recovery, setRecovery] = useState<{ latest: Note | null } | null>(null);
  const inFlight = useRef(false);
  const publishLabel = useRef<Note["mnpi_label"] | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const textId = useId();
  const editable = edition.status === "draft";
  const canPublish = editable || edition.status === "in_review";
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
  const changed = text !== edition.text || mnpiLabel !== edition.mnpi_label;
  const hasProseFigures = uncheckedProse || /\p{Decimal_Number}/u.test(text);
  const currentClaims = edition.id === note.id && edition.rev === note.rev ? claims : undefined;
  const hasAnalystOverride = currentClaims?.some((claim) => claim.kind === "Analyst") ?? false;
  const showUnchecked = hasProseFigures || hasAnalystOverride || edition.publishedAnalystOverride;
  const mismatches =
    currentClaims?.filter((claim) => claim.kind !== "Analyst" && claim.status === "mismatch") ?? [];
  const clientAllowsPublish = canPublish && !mnpiBlocked && mismatches.length === 0;
  const deltaBps = staleness?.deltaBps;
  const signedDelta = deltaBps && (/^[+-]/.test(deltaBps) ? deltaBps : `+${deltaBps}`);

  // A save can finish after an entitlement update or after the analyst leaves this note.
  useLayoutEffect(() => {
    publishLabel.current = clientAllowsPublish ? mnpiLabel : null;
    return () => {
      publishLabel.current = null;
    };
  }, [clientAllowsPublish, mnpiLabel]);

  async function act(action: Action, run: () => Promise<unknown>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setError(null);
    setPending(action);
    try {
      await run();
    } catch (failure) {
      const blocked = action === "publish" ? publishRefusal(failure) : null;
      if (blocked !== null) {
        setRefusal(blocked);
      } else {
        console.warn("Research note action failed", failure);
        setError(actionError(failure));
      }
    } finally {
      inFlight.current = false;
      setPending(null);
    }
  }

  async function saveDraft() {
    setRecovery(null);
    const saved = await notesApi
      .saveDraft(edition.id, {
        rev: edition.rev,
        title: edition.title,
        text,
        mnpi_label: mnpiLabel,
      })
      .catch(async (failure: unknown) => {
        if (
          !(failure instanceof RequestError) ||
          failure.status !== 409 ||
          failure.message !== "revision_conflict"
        ) {
          throw failure;
        }
        try {
          const latest = await notesApi.get(edition.id);
          if (
            latest.id !== edition.id ||
            !Number.isSafeInteger(latest.rev) ||
            latest.rev < edition.rev
          ) {
            throw new Error("The service did not confirm the latest research note revision.");
          }
          setRecovery({ latest });
        } catch (readFailure) {
          console.warn(
            "Could not read latest research note revision",
            readFailure instanceof RequestError ? readFailure.status : undefined,
          );
          setRecovery({ latest: null });
        }
        return null;
      });
    if (saved === null) return null;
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
    return saved;
  }

  async function publish() {
    const current = editable && changed ? await saveDraft() : edition;
    const requiredLabel = publishLabel.current;
    if (current === null || requiredLabel === null) return;
    if (requiredLabel === "private" && current.mnpi_label !== "private") {
      setError("The note’s access level changed. Save or reopen it before publishing.");
      return;
    }
    const published = await notesApi.publish(current.id, current.rev);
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
  }

  async function revise(issuer: string) {
    const draft = await notesApi.createDraft({
      issuer_id: issuer,
      title: edition.title,
      text: edition.text,
      mnpi_label: mnpiLabel,
      supersedes_id: edition.id,
    });
    if (
      !confirmsEdition(draft, "draft", mnpiLabel) ||
      draft.id === edition.id ||
      draft.supersedes_id !== edition.id
    ) {
      throw new Error("The service did not confirm a linked draft.");
    }
    setEdition(draft);
    setText(draft.text);
  }

  return (
    <div className="grid min-w-0 gap-4">
      {staleness && signedDelta && edition.id === note.id && (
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
      {edition.status !== "draft" && (
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-small font-medium text-text-secondary">
            {EDITION_LABELS[edition.status]}
          </p>
          {!canPublish && showUnchecked && <UncheckedProseBadge />}
        </div>
      )}
      {editable ? (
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
            readOnly={pending !== null}
            onChange={(event) => {
              setText(event.currentTarget.value);
            }}
            className="min-h-8 min-w-8 resize-y rounded-lg border border-border-control bg-surface-card p-3 text-body text-text-primary focus-visible:outline-2 focus-visible:outline-focus"
          />
          <div>
            <Button
              type="button"
              size="sm"
              color="secondary"
              className="min-h-8 min-w-8"
              isDisabled={!changed || text.trim() === "" || pending !== null}
              onPress={() => {
                void act("save", saveDraft);
              }}
            >
              Save draft
            </Button>
          </div>
        </div>
      ) : (
        <p className="max-w-[74ch] whitespace-pre-wrap wrap-break-word text-body text-text-primary">
          {edition.text}
        </p>
      )}
      {edition.status === "published" && (
        <div>
          <Button
            type="button"
            size="sm"
            color="secondary"
            className="min-h-8 min-w-8"
            isDisabled={!issuerId || pending !== null}
            onPress={() => {
              if (issuerId) void act("revise", () => revise(issuerId));
            }}
          >
            Create new draft revision
          </Button>
        </div>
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
            setEdition(latest);
            setText(latest.text);
            setRecovery(null);
            setRefusal((current) => (current === "forbidden" ? current : null));
          }}
        />
      )}
      {!!edition.entries?.length && (
        <ul aria-label="Kept passages" className="grid gap-2">
          {edition.entries.map((entry) => (
            <li key={entry.id} className="grid justify-items-start gap-1">
              <UncheckedProseBadge />
              <p className="min-w-0 whitespace-pre-wrap wrap-break-word">{entry.body}</p>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <p role="alert" className="max-w-[74ch] text-small text-error-text">
          {error}
        </p>
      )}
      {canPublish && (
        <PrePublishInspector
          noteId={edition.id}
          claims={currentClaims}
          mismatches={mismatches}
          mnpiBlocked={mnpiBlocked}
          mnpiDetail={mnpiDetail}
          uncheckedProse={hasProseFigures}
          serverBlock={
            refusal === null || refusal === "owner_decisions_pending"
              ? null
              : PUBLISH_REFUSALS[refusal]
          }
          announcePolicyHold={refusal === "owner_decisions_pending"}
          canPublish={text.trim() !== ""}
          busy={pending !== null || refusal === "owner_decisions_pending"}
          onPublish={() => {
            void act("publish", publish);
          }}
        />
      )}
    </div>
  );
}

export default function NoteEditorMode(props: Props = {}) {
  const { note, noteWritesEnabled } = props;
  const description =
    note?.title ??
    (noteWritesEnabled === true
      ? "Create a private draft with a linked conversation."
      : "Drafting and editing research notes are unavailable in this view.");
  return (
    <NoteModeFrame title="Note editor" description={description}>
      {note && (
        <NoteEdition key={`${String(note.id)}/${String(note.rev)}`} {...props} note={note} />
      )}
      {!note && noteWritesEnabled === true && <BoundNoteForm {...props} />}
    </NoteModeFrame>
  );
}
