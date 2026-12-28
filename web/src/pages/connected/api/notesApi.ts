import type { CohortComparisonPayload, JointComparisonPayload } from "../../iq/apiV2";
import type { ClaimCheck } from "../../iq/PrePublishInspector";
import { postJson, request, RequestError } from "../api";

const IQ = "/connected/iq";
const NOTES = `${IQ}/notes`;
const notePath = (id: number) => `${NOTES}/${String(id)}`;

type DraftContent = {
  title: string;
  text: string;
  mnpi_label: "public" | "private";
};
export type TypedResultAttachmentWire = {
  resultId: string;
  resultVersion: number;
  kind: string;
  stepId: string | null;
  variant: "direct" | "joint";
  structured: CohortComparisonPayload | JointComparisonPayload;
  sourcePins: readonly Record<string, unknown>[];
  claimBinding: Record<string, unknown>;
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
  typed_result?: TypedResultAttachmentWire | null;
  typedResult?: TypedResultAttachmentWire | null;
};

type PublicationAuthorityState = "held" | "d04a_controlled_proof";
export type PublicationStatus =
  "published" | "publication_recorded_delivery_pending" | "publication_recorded_delivery_withheld";
export type OmittedOperationItem = { id: string; operation: string; label: string };
type UnsupportedOperationItem = OmittedOperationItem & { reason: string };
type AudienceOption = { id: number; label: string };
export type PublishPreviewReply = {
  authorityState: PublicationAuthorityState;
  authorityReasons: readonly string[];
  resolverStatus: "ready" | "unavailable" | "empty";
  eligible: boolean;
  blockingReasons: readonly { code: string; subject: string; message: string }[];
  claims: readonly ClaimCheck[];
  unsupportedOperations: readonly UnsupportedOperationItem[];
  omittedOperations: readonly OmittedOperationItem[];
  canPreviewEligibleRowsOnly: boolean;
  advisories: readonly { code: string; subject: string }[];
  uncheckedProse: boolean;
  intendedAudience: readonly number[];
  availableAudience: readonly AudienceOption[];
  previewDigest: string;
  trace: {
    policyDigest: string;
    contentDigest: string | null;
    buildSha: string;
    venue: string;
    pins: readonly Record<string, unknown>[];
  };
};
export type PublicationReceipt = {
  authorId: number;
  publishedAt: string;
  eligibleRowsOnly: boolean;
  omittedOperations: readonly OmittedOperationItem[];
  intendedAudience: readonly number[];
  audienceLabels?: readonly AudienceOption[];
  trace: {
    operationId: string;
    policyDigest: string;
    contentDigest: string;
    pins: readonly Record<string, unknown>[];
    buildSha?: string;
    venue?: string;
  };
};

type ComponentRightEntry = {
  componentId: string;
  kind: string;
  display: boolean;
  process: boolean;
  quote: boolean;
  redistribute: boolean;
  export: boolean;
  reasons: readonly string[];
};

export type ComponentRights = Pick<
  ComponentRightEntry,
  "display" | "process" | "quote" | "redistribute" | "export"
> & { components: readonly ComponentRightEntry[] };

type EditionLineage = {
  priorEditionId: number | null;
  priorEditionTitle: string | null;
  priorEditionStatus: Note["status"] | null;
  successorEditionId: number | null;
  successorEditionTitle: string | null;
  successorEditionStatus: Note["status"] | null;
};

type EditionWithdrawal = {
  actorId: number;
  reason: string;
  successorNoteId: number | null;
  withdrawnAt: string;
};

export type DeliveryReceipt = {
  deliveryId: string;
  operationId: string;
  noteId: number;
  actorId: number;
  recipientId: number;
  recipientLabel: string;
  channel: "edition_link" | "offline_html";
  status: "delivered" | "withheld";
  editionUrl: string | null;
  rights: ComponentRights;
  exportSha256: string | null;
  recallLimitAcknowledged: boolean;
  deliveredAt: string;
};

export type DeliveriesReply = { deliveries: readonly DeliveryReceipt[] };
export type DeliverReply = DeliveriesReply & { replayed: boolean };
export type ExportHtmlReply = {
  replayed: boolean;
  filename: string;
  exportSha256: string;
  payloadSha256: string;
  delivery: DeliveryReceipt;
  html: string;
};

export type WithheldDelivery = Pick<DeliveryReceipt, "recipientId" | "rights"> & {
  status: "withheld";
};

type DistributionRefusal =
  | { error: "delivery_rights_denied"; deliveries: readonly WithheldDelivery[] }
  | { error: "export_not_permitted"; rights: ComponentRights };

export class DistributionError extends RequestError {
  constructor(readonly refusal: DistributionRefusal) {
    super(refusal.error, 403);
  }
}

type ReviewStatus = "open" | "no_change" | "revised" | "withdrawn";
export type ReviewEventHistory = {
  noteId: number;
  fromStatus: string | null;
  toStatus: string;
  recordedAt: string;
};
export type ReviewEvent = {
  eventId: string;
  eventRev: number;
  issuerId: string;
  instrumentId: string | null;
  scopeLevel: "issuer" | "instrument";
  status: ReviewStatus;
  reasonSummary: string;
  openedAt: string;
  lineageRootId: number | null;
  originNoteId: number | null;
  currentNoteId: number | null;
  dispositionNoteId: number | null;
  closedAt: string | null;
  closedByLabel: string | null;
  dispositionReason: string | null;
  canNoChange: boolean;
  canMarkRevised: boolean;
  canRevise: boolean;
  history: readonly ReviewEventHistory[];
} & (
  | {
      triggerKind: "signal_spread";
      evidence: {
        storyId: number;
        publishedAt: string;
        observationDate: string | null;
        beforeBps: string;
        afterBps: string;
        deltaBps: string;
        sourceRef: string;
        summary: string;
      };
    }
  | {
      triggerKind: "executed_terms";
      evidence: {
        replacementId: string;
        preliminaryDocId: string;
        executedDocId: string;
        boundClaimId: string | null;
        preliminaryUrl: string;
        executedUrl: string;
        summary: string;
      };
    }
);
export type NoteReviewsResponse = {
  noteId: number;
  openCount: number;
  openItems: readonly ReviewEvent[];
  historyItems: readonly ReviewEvent[];
  reviewStateToken?: string;
  feedsAllowlistEmpty: boolean;
  manualFallback: string;
};
export type ReviewQueueResponse = {
  items: readonly ReviewEvent[];
  openCount: number;
  total: number;
  feedsAllowlistEmpty: boolean;
};
export type DispositionInput = {
  disposition: "no_change" | "revised";
  expected_event_rev: number;
  operation_id: string;
  reason?: string;
  successor_note_id?: number;
};

export type DocVersion = {
  docId: string;
  issuerId: string;
  instrumentId: string;
  evidenceUrl: string;
  title: string;
  stage: "preliminary" | "executed";
};
export type DocPin = DocVersion & {
  role: "current_basis" | "historical_comparison";
  claimId: string | null;
};
export type DocPinsReply = {
  noteId: number;
  pins: readonly DocPin[];
  availableDocuments: readonly DocVersion[];
};
export type DocPinInput = {
  doc_id: string;
  role: DocPin["role"];
  expected_rev: number;
  operation_id: string;
  claim_id?: string | null;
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
  publicationStatus?: PublicationStatus | null;
  pendingOperationId?: string | null;
  publicationReceipt?: PublicationReceipt | null;
  lineage?: EditionLineage;
  withdrawal?: EditionWithdrawal;
  rights?: ComponentRights;
  canCreateReplacement?: boolean;
  openReviewCount?: number;
  reviewStateToken?: string;
  reviewSummary?: NoteReviewsResponse;
  replayed?: boolean;
};

export const TERMINAL_EDITION_STATUSES = new Set<Note["status"]>([
  "published",
  "superseded",
  "withdrawn",
]);

export function editionGovernance({
  supersedes_id,
  lineage,
  withdrawal,
  rights,
  status,
  publicationStatus,
  publicationReceipt,
  canCreateReplacement,
  openReviewCount,
  reviewStateToken,
}: Pick<
  Note,
  | "lineage"
  | "withdrawal"
  | "rights"
  | "status"
  | "publicationStatus"
  | "publicationReceipt"
  | "canCreateReplacement"
  | "openReviewCount"
  | "reviewStateToken"
> & { supersedes_id?: number | null }) {
  return {
    supersedes_id,
    lineage,
    withdrawal,
    rights,
    status,
    publicationStatus,
    publicationReceipt,
    canCreateReplacement,
    openReviewCount,
    reviewStateToken,
  };
}

type RedactedPublicationReply = Pick<Note, "id" | "status"> & {
  publicationStatus: "published" | "publication_recorded_delivery_withheld";
  replayed: boolean;
};

type PublicationReply = Note | RedactedPublicationReply;

export function isRedactedPublicationReply(
  reply: PublicationReply,
): reply is RedactedPublicationReply {
  return (
    (reply.publicationStatus === "published" ||
      reply.publicationStatus === "publication_recorded_delivery_withheld") &&
    !("rev" in reply || "text" in reply || "publicationReceipt" in reply)
  );
}

export function isRedactedReplay(
  note: Pick<Note, "publicationStatus" | "title" | "text" | "entries" | "publicationReceipt">,
) {
  return (
    (note.publicationStatus === "publication_recorded_delivery_withheld" ||
      note.publicationStatus === "published") &&
    !note.title &&
    !note.text &&
    !note.entries?.length &&
    !note.publicationReceipt
  );
}

type PreviewInput = {
  rev: number;
  intendedAudience?: readonly number[];
  eligibleRowsOnly?: boolean;
};
type PublishOptions = Omit<PreviewInput, "rev"> & {
  operationId?: string;
  previewDigest?: string;
  addressedEventIds?: readonly string[];
};
export type PendingPublishOperation = Required<Omit<PublishOptions, "addressedEventIds">> & {
  addressedEventIds?: readonly string[];
  noteId: number;
  expectedRev: number;
};

const pendingPublishKey = (noteId: number) => `credit-os:note-publish:${String(noteId)}`;
const positiveId = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value > 0;

export function savePendingPublish(operation: PendingPublishOperation): boolean {
  try {
    sessionStorage.setItem(pendingPublishKey(operation.noteId), JSON.stringify(operation));
    return true;
  } catch {
    console.warn("Publication recovery could not write session storage.");
    return false;
  }
}

export function loadPendingPublish(noteId: number): PendingPublishOperation | null {
  let raw: string | null;
  try {
    raw = sessionStorage.getItem(pendingPublishKey(noteId));
  } catch {
    console.warn("Publication recovery could not read session storage.");
    return null;
  }
  if (raw === null) return null;
  try {
    const value = JSON.parse(raw) as Partial<PendingPublishOperation> | null;
    const addressedEventIds = value?.addressedEventIds;
    if (
      value?.noteId !== noteId ||
      !positiveId(value.expectedRev) ||
      typeof value.operationId !== "string" ||
      !value.operationId.trim() ||
      typeof value.previewDigest !== "string" ||
      !value.previewDigest.trim() ||
      typeof value.eligibleRowsOnly !== "boolean" ||
      !Array.isArray(value.intendedAudience) ||
      value.intendedAudience.length === 0 ||
      !value.intendedAudience.every(positiveId) ||
      new Set(value.intendedAudience).size !== value.intendedAudience.length ||
      (addressedEventIds !== undefined &&
        (!Array.isArray(addressedEventIds) ||
          !addressedEventIds.every((id: unknown) => typeof id === "string" && id.trim() !== "") ||
          new Set(addressedEventIds).size !== addressedEventIds.length))
    ) {
      return null;
    }
    return {
      noteId,
      expectedRev: value.expectedRev,
      operationId: value.operationId,
      previewDigest: value.previewDigest,
      eligibleRowsOnly: value.eligibleRowsOnly,
      intendedAudience: value.intendedAudience,
      ...(addressedEventIds === undefined ? {} : { addressedEventIds }),
    };
  } catch {
    return null;
  }
}

export function clearPendingPublish(noteId: number): void {
  try {
    sessionStorage.removeItem(pendingPublishKey(noteId));
  } catch {
    console.warn("Publication recovery could not clear session storage.");
  }
}
type DraftInput = DraftContent &
  (
    | { issuer_id: string; supersedes_id?: number }
    | { issuer_id?: string | null; supersedes_id: number }
  );

function isAudienceOption(value: unknown): value is AudienceOption {
  return (
    value !== null &&
    typeof value === "object" &&
    "id" in value &&
    typeof value.id === "number" &&
    Number.isSafeInteger(value.id) &&
    value.id > 0 &&
    "label" in value &&
    typeof value.label === "string" &&
    value.label.trim() !== ""
  );
}

function normalizeNote(note: Note): Note {
  const receipt = note.publicationReceipt;
  const labels: unknown = receipt?.audienceLabels;
  if (receipt && labels !== undefined) {
    note = {
      ...note,
      publicationReceipt: {
        ...receipt,
        audienceLabels: Array.isArray(labels) ? labels.filter(isAudienceOption) : undefined,
      },
    };
  }
  if (!note.entries?.some((entry) => entry.typed_result !== undefined)) return note;
  return {
    ...note,
    entries: note.entries.map((entry) =>
      entry.typed_result === undefined ? entry : { ...entry, typedResult: entry.typed_result },
    ),
  };
}

const requestNote = (path: string, init?: RequestInit) =>
  request<Note>(path, init).then(normalizeNote);

async function requestDistribution<T>(path: string, payload: object): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...postJson(payload) });
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "error" in body && typeof body.error === "string") {
    if (response.status === 403) {
      if (
        body.error === "delivery_rights_denied" &&
        "deliveries" in body &&
        Array.isArray(body.deliveries)
      ) {
        throw new DistributionError({
          error: body.error,
          deliveries: body.deliveries as WithheldDelivery[],
        });
      }
      if (
        body.error === "export_not_permitted" &&
        "rights" in body &&
        body.rights &&
        typeof body.rights === "object"
      ) {
        throw new DistributionError({ error: body.error, rights: body.rights as ComponentRights });
      }
    }
    throw new RequestError(body.error, response.status);
  }
  if (!response.ok || body === null) {
    throw new RequestError(
      "The service could not complete the distribution request.",
      response.status,
    );
  }
  return body as T;
}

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
    ...(entry.typed_result === undefined
      ? {}
      : { typed_result: entry.typed_result, typedResult: entry.typed_result }),
  };
}

type NoteEntry = ReturnType<typeof fromEntryWire>;
export type NoteOperationReceiptWire = { operation_id: string; replayed: boolean; note: Note };
export type NoteOperationReceipt = {
  operationId: string;
  replayed: boolean;
  note: Note;
  authorId?: number;
  sessionId?: string | null;
  entries: readonly NoteEntry[];
};

function fromNoteWire(note: Note) {
  return {
    note: normalizeNote(note),
    authorId: note.author_id,
    sessionId: note.session_id,
    entries: note.entries?.map(fromEntryWire) ?? [],
  };
}

function fromReceiptWire(receipt: NoteOperationReceiptWire): NoteOperationReceipt {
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
  title?: string;
  issuerId?: string;
  sessionId?: string;
};
type KeepSource = {
  operationId: string;
  sourceSessionId: string;
  sourceMessageId: number | null;
  sourceResultId?: string;
  sourceResultVersion?: number;
  text?: string;
};
export type KeepNewInput = KeepSource;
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
    source_result_id: input.sourceResultId,
    source_result_version: input.sourceResultVersion,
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

function publishNote(id: number, rev: number): Promise<Note>;
function publishNote(id: number, rev: number, options: PublishOptions): Promise<PublicationReply>;
async function publishNote(id: number, rev: number, options?: PublishOptions) {
  const path = `${notePath(id)}/publish`;
  const init = postJson({
    rev,
    operation_id: options?.operationId,
    intended_audience: options?.intendedAudience,
    eligible_rows_only: options?.eligibleRowsOnly,
    preview_digest: options?.previewDigest,
    addressed_event_ids: options?.addressedEventIds,
  });
  if (options === undefined) return requestNote(path, init);
  const reply = await request<PublicationReply>(path, init);
  return isRedactedPublicationReply(reply) ? reply : normalizeNote(reply);
}

export const notesApi = {
  list: (issuerId?: string, signal?: AbortSignal) =>
    request<{ notes: readonly Note[] }>(
      issuerId === undefined ? NOTES : `${NOTES}?issuer_id=${encodeURIComponent(issuerId)}`,
      { signal },
    ).then(({ notes }) => ({ notes: notes.map(normalizeNote) })),
  listOptional: async (signal?: AbortSignal) => {
    const wire = await request<{ available?: boolean; notes?: readonly Note[] }>(
      `${NOTES}?optional=1`,
      { signal },
    );
    if (wire.available === false) return { available: false, notes: [] };
    if (!Array.isArray(wire.notes)) throw new Error("The service did not return a notes list.");
    return { available: true, notes: wire.notes.map(normalizeNote) };
  },
  get: (id: number, signal?: AbortSignal) => requestNote(notePath(id), { signal }),
  listDocPins: (noteId: number, signal?: AbortSignal) =>
    request<DocPinsReply>(`${notePath(noteId)}/doc-pins`, { signal }),
  pinDocument: (noteId: number, input: DocPinInput) =>
    request<{ rev: number; doc_id: string; replayed: boolean }>(
      `${notePath(noteId)}/doc-pins`,
      postJson(input),
    ),
  listReviews: (noteId: number, signal?: AbortSignal) =>
    request<NoteReviewsResponse>(`${notePath(noteId)}/reviews`, { signal }),
  listReviewQueue: (signal?: AbortSignal) =>
    request<ReviewQueueResponse>(`${IQ}/review-queue`, { signal }),
  recordDisposition: (noteId: number, eventId: string, input: DispositionInput) =>
    request<{ event: ReviewEvent; replayed: boolean }>(
      `${notePath(noteId)}/reviews/${encodeURIComponent(eventId)}/disposition`,
      postJson({
        ...input,
        successor_note_id: input.disposition === "revised" ? input.successor_note_id : undefined,
      }),
    ),
  createDraft: (draft: DraftInput) => requestNote(NOTES, postJson(draft)),
  saveDraft: (id: number, draft: DraftContent & { rev: number }) =>
    requestNote(notePath(id), { ...postJson(draft), method: "PATCH" }),
  publishPreview: (id: number, input: PreviewInput, signal?: AbortSignal) => {
    let query = `rev=${String(input.rev)}`;
    if (input.eligibleRowsOnly !== undefined) {
      query += `&eligible_rows_only=${input.eligibleRowsOnly ? "1" : "0"}`;
    }
    if (input.intendedAudience?.length) {
      query += `&intended_audience=${input.intendedAudience.join(",")}`;
    }
    return request<PublishPreviewReply>(`${notePath(id)}/publish-preview?${query}`, {
      method: "GET",
      signal,
    });
  },
  publish: publishNote,
  deliver: (
    id: number,
    input: { operationId: string; recipients: readonly number[]; channel?: "edition_link" },
  ) =>
    requestDistribution<DeliverReply>(`${notePath(id)}/deliver`, {
      operation_id: input.operationId,
      recipients: input.recipients,
      channel: input.channel,
    }),
  listDeliveries: (id: number, signal?: AbortSignal) =>
    request<DeliveriesReply>(`${notePath(id)}/deliveries`, { signal }),
  exportOfflineHtml: (
    id: number,
    input: { operationId: string; recallLimitAcknowledged: boolean },
  ) =>
    requestDistribution<ExportHtmlReply>(`${notePath(id)}/export`, {
      operation_id: input.operationId,
      recall_limit_acknowledged: input.recallLimitAcknowledged,
      format: "html",
    }),
  withdraw: (
    id: number,
    rev: number,
    options?: { reason?: string; successorNoteId?: number | null },
  ) =>
    requestNote(
      `${notePath(id)}/withdraw`,
      postJson({ rev, reason: options?.reason, successor_note_id: options?.successorNoteId }),
    ),
  startBoundNote: (input: StartBoundNoteInput) =>
    request<NoteOperationReceiptWire>(
      `${NOTES}/bound`,
      postJson({
        operation_id: input.operationId,
        title: input.title,
        issuer_id: input.issuerId,
        session_id: input.sessionId,
      }),
    ).then((wire) => {
      const receipt = confirmReceipt(wire, input.operationId);
      if (!receipt.sessionId || (input.sessionId && input.sessionId !== receipt.sessionId))
        throw new Error("The service did not confirm a bound conversation.");
      return receipt;
    }),
  // The server determines the title, issuer scope, and sensitivity of the new draft.
  keepToNewNote: (input: KeepNewInput) => keep(input, {}),
  keepToExistingNote: (id: number, input: KeepExistingInput) =>
    keep(input, { expected_rev: input.expectedRev }, id),
} as const;
