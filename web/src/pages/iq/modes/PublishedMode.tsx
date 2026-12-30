import { useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { notesApi, type Note, type PublicationStatus } from "../../connected/api/notesApi";
import { useResource } from "../../connected/useResource";
import { formatUtcTimestamp } from "../PrePublishInspector";
import NoteModeFrame from "./NoteModeFrame";

const STATUS_LABELS: Record<PublicationStatus, string> = {
  published: "Published edition",
  publication_recorded_delivery_pending: "Receipt pending",
  publication_recorded_delivery_withheld: "Delivery withheld",
};

type Listing = { notes?: readonly Note[]; unavailable?: boolean };
type Props = {
  listing?: Listing;
  onSelectNote?: (noteId: number) => void;
  viewerId?: number;
};

function EditionRows({
  notes,
  onSelectNote,
  allowLegacyDetails = false,
}: {
  notes: readonly Note[];
  onSelectNote?: Props["onSelectNote"];
  allowLegacyDetails?: boolean;
}) {
  return (
    <ul className="grid gap-2">
      {notes.map((note) => {
        const count = note.openReviewCount ?? 0;
        const receipt = note.publicationReceipt;
        const publishedAt = receipt?.publishedAt;
        const historicalLabel =
          note.status === "withdrawn" ? "Withdrawn edition" : "Superseded edition";
        return (
          <li
            key={note.id}
            className="grid min-w-0 gap-2 rounded-lg border border-border-hairline bg-surface-card p-3"
          >
            <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
              {allowLegacyDetails && note.publicationStatus == null ? (
                <details className="min-w-0 wrap-anywhere">
                  <summary className="min-h-8 cursor-pointer font-medium">{note.title}</summary>
                  <p className="max-w-[74ch] whitespace-pre-wrap wrap-anywhere">{note.text}</p>
                </details>
              ) : (
                <h2 className="min-w-0 font-medium wrap-anywhere">{note.title}</h2>
              )}
              {onSelectNote ? (
                <Button
                  type="button"
                  color="secondary"
                  size="sm"
                  onPress={() => {
                    onSelectNote(note.id);
                  }}
                >
                  Open edition
                </Button>
              ) : (
                <Button color="secondary" size="sm" href={`?mode=note&noteId=${String(note.id)}`}>
                  Open edition
                </Button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-text-secondary">
              <span className="rounded-md bg-surface-subtle px-2 py-1 font-medium">
                {note.status === "published"
                  ? STATUS_LABELS[note.publicationStatus ?? "published"]
                  : historicalLabel}
              </span>
              {receipt?.eligibleRowsOnly && (
                <span className="rounded-md bg-surface-subtle px-2 py-1 font-medium">
                  Eligible rows only
                </span>
              )}
              {count > 0 && (
                <span className="rounded-md bg-surface-subtle px-2 py-1 font-medium tabular-nums">
                  {count} {count === 1 ? "review open" : "reviews open"}
                </span>
              )}
              {publishedAt && <time dateTime={publishedAt}>{formatUtcTimestamp(publishedAt)}</time>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function EditionList({
  listing,
  onSelectNote,
  viewerId,
  allowLegacyDetails = false,
}: Required<Pick<Props, "listing">> & Omit<Props, "listing"> & { allowLegacyDetails?: boolean }) {
  const { notes, unavailable } = listing;
  const editions = notes?.filter((note) => note.status === "published");
  const history = notes?.filter(
    (note) =>
      viewerId != null &&
      (note.author_id ?? note.publicationReceipt?.authorId) === viewerId &&
      (note.status === "withdrawn" || note.status === "superseded"),
  );
  // Retain the original list behavior for servers returning pre-40A editions.
  const [legacy, setLegacy] = useState(false);
  if (allowLegacyDetails && editions?.length) {
    const isLegacy = editions.every((note) => note.publicationStatus == null);
    if (isLegacy !== legacy) setLegacy(isLegacy);
  }
  if (unavailable) return <p role="alert">Published editions are unavailable.</p>;
  if (!editions) return <p role="status">Loading published editions…</p>;
  return (
    <section
      aria-label="Published notes"
      className="grid min-w-0 gap-3 text-small text-text-primary"
    >
      {editions.length === 0 ? (
        <p>{legacy ? "No published notes" : "No published editions."}</p>
      ) : (
        <EditionRows
          notes={editions}
          onSelectNote={onSelectNote}
          allowLegacyDetails={allowLegacyDetails}
        />
      )}
      {!!history?.length && (
        <section
          aria-label="Edition history"
          className="grid min-w-0 gap-2 border-t border-border-hairline pt-3"
        >
          <h2 className="font-medium">Edition history</h2>
          <EditionRows notes={history} onSelectNote={onSelectNote} />
        </section>
      )}
    </section>
  );
}

const loadNotes = (signal: AbortSignal) => notesApi.list(undefined, signal);

function RequestedEditions({ onSelectNote, viewerId }: Omit<Props, "listing">) {
  const { value, error } = useResource(loadNotes);
  return (
    <EditionList
      listing={{ notes: value?.notes, unavailable: Boolean(error) }}
      onSelectNote={onSelectNote}
      viewerId={viewerId}
    />
  );
}

export default function PublishedMode({ listing, onSelectNote, viewerId }: Props = {}) {
  return (
    <NoteModeFrame title="Published notes" description="Published research notes you can access.">
      {listing ? (
        <EditionList
          listing={listing}
          onSelectNote={onSelectNote}
          viewerId={viewerId}
          allowLegacyDetails
        />
      ) : (
        <RequestedEditions onSelectNote={onSelectNote} viewerId={viewerId} />
      )}
    </NoteModeFrame>
  );
}
