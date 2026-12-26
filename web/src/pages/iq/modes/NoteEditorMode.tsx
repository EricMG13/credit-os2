import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { RequestError } from "../../connected/api";
import { notesApi } from "../../connected/api/notesApi";
import PrePublishInspector, { UncheckedProseBadge } from "../PrePublishInspector";
import type { ClaimCheck } from "../PrePublishInspector";
import NoteModeFrame from "./NoteModeFrame";

type Note = Pick<
  Awaited<ReturnType<typeof notesApi.get>>,
  "id" | "rev" | "status" | "title" | "text" | "mnpi_label"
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
    const saved = await notesApi.saveDraft(edition.id, {
      rev: edition.rev,
      title: edition.title,
      text,
      mnpi_label: mnpiLabel,
    });
    if (
      !confirmsEdition(saved, "draft", mnpiLabel) ||
      saved.id !== edition.id ||
      saved.rev <= edition.rev
    ) {
      throw new Error("The service did not confirm an updated draft.");
    }
    setEdition(saved);
    setText(saved.text);
    setRefusal((current) => (current === "forbidden" ? current : null));
    return saved;
  }

  async function publish() {
    const current = editable && changed ? await saveDraft() : edition;
    const requiredLabel = publishLabel.current;
    if (requiredLabel === null) return;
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
  const { note } = props;
  const description =
    note?.title ?? "Drafting and editing research notes are unavailable in this view.";
  return (
    <NoteModeFrame title="Note editor" description={description}>
      {note && (
        <NoteEdition key={`${String(note.id)}/${String(note.rev)}`} {...props} note={note} />
      )}
    </NoteModeFrame>
  );
}
