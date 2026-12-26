import { postJson, request, RequestError } from "../api";

const NOTES = "/connected/iq/notes";
const notePath = (id: number) => `${NOTES}/${String(id)}`;

type DraftContent = {
  title: string;
  text: string;
  mnpi_label: "public" | "private";
};
type NoteEntryWire = {
  id: number;
  author_id: number;
  source_session_id: string | null;
  source_message_id: number | null;
  source_label: "public" | "private";
  verification_state: "unchecked";
  body: string;
  created_at: string;
};

export type Note = DraftContent & {
  id: number;
  issuer_id?: string | null;
  author_id?: number;
  session_id?: string | null;
  entries?: readonly NoteEntryWire[];
  rev: number;
  status: "draft" | "in_review" | "published" | "superseded" | "withdrawn";
  supersedes_id: number | null;
  snapshot_revision_id: number | null;
  snapshot_html_sha256: string | null;
};
type DraftInput = DraftContent & { issuer_id: string; supersedes_id?: number };

function fromEntryWire(entry: NoteEntryWire) {
  return {
    id: entry.id,
    authorId: entry.author_id,
    sourceSessionId: entry.source_session_id,
    sourceMessageId: entry.source_message_id,
    sourceLabel: entry.source_label,
    verificationState: entry.verification_state,
    body: entry.body,
    createdAt: entry.created_at,
  };
}

export type NoteEntry = ReturnType<typeof fromEntryWire>;
export type NoteOperationReceiptWire = { operation_id: string; replayed: boolean; note: Note };
export type NoteOperationReceipt = {
  operationId: string;
  replayed: boolean;
  note: Note;
  authorId?: number;
  sessionId?: string | null;
  entries: readonly NoteEntry[];
};

export function fromNoteWire(note: Note) {
  return {
    note,
    authorId: note.author_id,
    sessionId: note.session_id,
    entries: note.entries?.map(fromEntryWire) ?? [],
  };
}

export function fromReceiptWire(receipt: NoteOperationReceiptWire): NoteOperationReceipt {
  return {
    operationId: receipt.operation_id,
    replayed: receipt.replayed,
    ...fromNoteWire(receipt.note),
  };
}

function confirmReceipt(
  wire: NoteOperationReceiptWire | null,
  operationId: string,
  noteId?: number,
) {
  if (
    wire?.operation_id !== operationId ||
    typeof wire.replayed !== "boolean" ||
    !Number.isSafeInteger(wire.note.id) ||
    wire.note.id <= 0 ||
    (noteId !== undefined && wire.note.id !== noteId)
  ) {
    throw new Error("The service did not confirm the expected research note operation.");
  }
  return fromReceiptWire(wire);
}

export type StartBoundNoteInput = {
  operationId: string;
  title: string;
  text?: string;
  issuerId?: string;
  mnpiLabel?: DraftContent["mnpi_label"];
  sessionId?: string;
};
type KeepSource = {
  operationId: string;
  sourceSessionId: string;
  sourceMessageId: number;
  text: string;
};
export type KeepNewInput = KeepSource &
  Partial<Pick<StartBoundNoteInput, "title" | "issuerId" | "mnpiLabel">>;
export type KeepExistingInput = KeepSource & { expectedRev: number };

export class NoteRevisionConflict extends RequestError {
  constructor(
    readonly currentRev: number,
    readonly currentText: string,
  ) {
    super("revision_conflict", 409);
  }
}

// Keep needs the structured 409 body, which the shared request helper discards.
async function keep(input: KeepSource, fields: object, noteId?: number) {
  const path = noteId === undefined ? `${NOTES}/keep` : `${notePath(noteId)}/keep`;
  const payload = {
    operation_id: input.operationId,
    source_session_id: input.sourceSessionId,
    source_message_id: input.sourceMessageId,
    text: input.text,
    ...fields,
  };
  const response = await fetch(path, { cache: "no-store", ...postJson(payload) });
  if (response.status === 401 || response.status === 403 || response.status === 404) {
    throw new RequestError("not_found", response.status);
  }
  const body: unknown = await response.json();
  if (body && typeof body === "object" && "error" in body && typeof body.error === "string") {
    if (
      response.status === 409 &&
      body.error === "revision_conflict" &&
      "current_rev" in body &&
      typeof body.current_rev === "number" &&
      Number.isSafeInteger(body.current_rev) &&
      body.current_rev > 0 &&
      "current_text" in body &&
      typeof body.current_text === "string"
    ) {
      throw new NoteRevisionConflict(body.current_rev, body.current_text);
    }
    throw new RequestError(body.error, response.status);
  }
  if (!response.ok) throw new RequestError("keep_unavailable", response.status);
  return confirmReceipt(body as NoteOperationReceiptWire | null, payload.operation_id, noteId);
}

export const notesApi = {
  list: (issuerId?: string, signal?: AbortSignal) =>
    request<{ notes: readonly Note[] }>(
      issuerId === undefined ? NOTES : `${NOTES}?issuer_id=${encodeURIComponent(issuerId)}`,
      { signal },
    ),
  get: (id: number, signal?: AbortSignal) => request<Note>(notePath(id), { signal }),
  createDraft: (draft: DraftInput) => request<Note>(NOTES, postJson(draft)),
  saveDraft: (id: number, draft: DraftContent & { rev: number }) =>
    request<Note>(notePath(id), { ...postJson(draft), method: "PATCH" }),
  publish: (id: number, rev: number) => request<Note>(`${notePath(id)}/publish`, postJson({ rev })),
  withdraw: (id: number, rev: number) =>
    request<Note>(`${notePath(id)}/withdraw`, postJson({ rev })),
  startBoundNote: (input: StartBoundNoteInput) => {
    // The bound route creates an empty private draft. Preserve supplied prose on refusal.
    if (input.text || input.mnpiLabel === "public")
      return Promise.reject(new Error("The bound-note service requires an empty private draft."));
    return request<NoteOperationReceiptWire>(
      `${NOTES}/bound`,
      postJson({
        operation_id: input.operationId,
        title: input.title,
        issuer_id: input.issuerId,
        session_id: input.sessionId,
      }),
    ).then((receipt) => confirmReceipt(receipt, input.operationId));
  },
  // The server determines the title, issuer scope, and sensitivity of the new draft.
  keepToNewNote: (input: KeepNewInput) => keep(input, {}),
  keepToExistingNote: (id: number, input: KeepExistingInput) =>
    keep(input, { expected_rev: input.expectedRev }, id),
} as const;
