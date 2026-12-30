import { RequestError } from "../../connected/api";
import {
  notesApi,
  NoteRevisionConflict,
  type KeepExistingInput,
  type KeepNewInput,
  type NoteOperationReceipt,
} from "../../connected/api/notesApi";

export type KeepRequest = Readonly<
  (KeepNewInput & { targetNoteId: null }) | (KeepExistingInput & { targetNoteId: number })
>;
type PendingKeep = KeepRequest & { status: "pending" };
export type KeepItem =
  | PendingKeep
  | (KeepRequest & { status: "completed"; receipt: NoteOperationReceipt })
  | (KeepRequest & { status: "failed" })
  | (KeepRequest & { status: "stale"; currentRev: number; currentText: string })
  | (Pick<KeepRequest, "operationId" | "targetNoteId"> & { status: "refused"; message: string });

let items: readonly KeepItem[] = [];
let actorId: number | null = null;
let epoch = 0;
const lanes = new Map<number, Promise<KeepItem | undefined>>();
const latestRevByNote = new Map<number, number>();
const completed = new Map<string, { noteId: number; resultIds: readonly string[] }>();
let invalidationEpoch = 0;
const resultEpochs = new Map<string, number>();
const noteEpochs = new Map<number, number>();
type Revocation = {
  sessionId: string;
  resultId?: string | null;
  messageId?: number | null;
  noteId?: number | null;
};
const revocationListeners = new Set<(event: Revocation) => void>();

export function subscribeRevocations(listener: (event: Revocation) => void) {
  revocationListeners.add(listener);
  return () => {
    revocationListeners.delete(listener);
  };
}
const listeners = new Set<() => void>();

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const getItems = () => items;

function publish(next: readonly KeepItem[]) {
  items = next;
  for (const listener of listeners) listener();
}

export function setKeepQueueActor(next: number | null) {
  if (actorId === next) return;
  actorId = next;
  epoch += 1;
  lanes.clear();
  latestRevByNote.clear();
  completed.clear();
  resultEpochs.clear();
  noteEpochs.clear();
  publish([]);
}

const answerKey = (request: KeepRequest) =>
  JSON.stringify([
    request.sourceSessionId,
    request.sourceMessageId,
    request.sourceResultId ?? null,
    request.sourceResultVersion ?? null,
    request.targetNoteId,
  ]);

export function clearKeepForNote(noteId: number) {
  noteEpochs.set(noteId, ++invalidationEpoch);
  lanes.delete(noteId);
  latestRevByNote.delete(noteId);
  for (const [key, receipt] of completed) {
    if (receipt.noteId === noteId) completed.delete(key);
  }
  publish(
    items.filter(
      (item) =>
        item.status === "refused" ||
        (item.targetNoteId !== noteId &&
          (item.status !== "completed" || item.receipt.note.id !== noteId)),
    ),
  );
}

export function clearKeepForResult(resultId: string) {
  resultEpochs.set(resultId, ++invalidationEpoch);
  const affectedNotes = new Set<number>();
  for (const receipt of completed.values()) {
    if (receipt.resultIds.includes(resultId)) affectedNotes.add(receipt.noteId);
  }
  for (const item of items) {
    if (item.status === "refused" || item.sourceResultId !== resultId) continue;
    if (item.targetNoteId !== null) affectedNotes.add(item.targetNoteId);
  }
  for (const noteId of affectedNotes) clearKeepForNote(noteId);
  publish(items.filter((item) => item.status === "refused" || item.sourceResultId !== resultId));
}

function settledFailure(item: PendingKeep, failure: unknown): KeepItem {
  if (failure instanceof NoteRevisionConflict) {
    return {
      ...item,
      status: "stale",
      currentRev: failure.currentRev,
      currentText: failure.currentText,
    };
  }
  if (failure instanceof RequestError && [400, 401, 403, 404, 409, 422].includes(failure.status)) {
    return {
      operationId: item.operationId,
      targetNoteId: item.targetNoteId,
      status: "refused",
      message:
        failure.status === 422 && failure.message === "audience_restriction"
          ? "This answer can’t be shared with the note’s audience."
          : "This answer couldn’t be kept.",
    };
  }
  // Log the failure category only. The request and error body can contain private prose.
  console.warn(
    "Keep could not be confirmed",
    failure instanceof RequestError ? failure.status : undefined,
  );
  return { ...item, status: "failed" };
}

async function dispatch(
  item: PendingKeep,
  generation: number,
  scheduledAt: number,
  retry: boolean,
) {
  const current = () => generation === epoch && items.includes(item);
  if (!current()) return;
  const sent =
    item.targetNoteId !== null && !retry
      ? {
          ...item,
          expectedRev: Math.max(item.expectedRev, latestRevByNote.get(item.targetNoteId) ?? 0),
        }
      : item;
  let result: KeepItem;
  try {
    const receipt =
      sent.targetNoteId === null
        ? await notesApi.keepToNewNote(sent)
        : await notesApi.keepToExistingNote(sent.targetNoteId, sent);
    if (!current()) return;
    const resultIds = receipt.entries.flatMap(({ typedResult }) =>
      typedResult ? [typedResult.resultId] : [],
    );
    if (sent.sourceResultId) resultIds.push(sent.sourceResultId);
    if (
      (noteEpochs.get(receipt.note.id) ?? 0) > scheduledAt ||
      resultIds.some((id) => (resultEpochs.get(id) ?? 0) > scheduledAt)
    ) {
      publish(items.filter((candidate) => candidate !== item));
      return;
    }
    if (sent.targetNoteId !== null) {
      const target = sent.targetNoteId;
      latestRevByNote.set(target, Math.max(latestRevByNote.get(target) ?? 0, receipt.note.rev));
    }
    completed.set(answerKey(sent), { noteId: receipt.note.id, resultIds });
    result = { ...sent, status: "completed", receipt };
  } catch (failure) {
    if (generation !== epoch) return;
    if (failure instanceof RequestError && failure.status === 404) {
      const refusal = settledFailure(sent, failure);
      if (current()) publish(items.map((candidate) => (candidate === item ? refusal : candidate)));
      for (const listener of revocationListeners)
        listener({
          sessionId: sent.sourceSessionId,
          resultId: sent.sourceResultId,
          messageId: sent.sourceMessageId,
          noteId: sent.targetNoteId,
        });
      return refusal;
    }
    if (!current()) return;
    result = settledFailure(sent, failure);
  }
  publish(items.map((current) => (current === item ? result : current)));
  return result;
}

function schedule(item: PendingKeep, retry = false) {
  const generation = epoch;
  const scheduledAt = invalidationEpoch;
  const target = item.targetNoteId;
  if (target === null) return dispatch(item, generation, scheduledAt, retry);
  const previous = lanes.get(target);
  // A failed prior keep must not stall or leak the lane for later keeps on the same note.
  const next = previous
    ? previous.catch(() => undefined).then(() => dispatch(item, generation, scheduledAt, retry))
    : dispatch(item, generation, scheduledAt, retry);
  lanes.set(target, next);
  const clearLane = () => {
    if (lanes.get(target) === next) lanes.delete(target);
  };
  void next.then(clearLane, (failure: unknown) => {
    const name = failure instanceof Error ? failure.name : undefined;
    console.warn("Keep queue lane task failed", name);
    clearLane();
  });
  return next;
}

export function enqueueKeep(request: KeepRequest, noteWritesEnabled?: boolean) {
  // Operation IDs are unique per actor on the server. A reused ID cannot be retargeted.
  if (
    noteWritesEnabled !== true ||
    actorId === null ||
    completed.has(answerKey(request)) ||
    items.some(
      (item) =>
        item.operationId === request.operationId ||
        ((item.status === "pending" || item.status === "failed") &&
          answerKey(item) === answerKey(request)),
    )
  ) {
    return;
  }
  const item: PendingKeep = { ...request, status: "pending" };
  publish([...items, item]);
  return schedule(item);
}

export function retryKeep(operationId: string, noteWritesEnabled?: boolean) {
  if (noteWritesEnabled !== true || actorId === null) return;
  const failed = items.find((item) => item.operationId === operationId);
  if (failed?.status !== "failed") return;
  const pending: PendingKeep = { ...failed, status: "pending" };
  publish(items.map((item) => (item === failed ? pending : item)));
  return schedule(pending, true);
}

export function dismissItem(operationId: string) {
  const next = items.filter(
    (item) => item.operationId !== operationId || item.status === "pending",
  );
  if (next.length !== items.length) publish(next);
}

export function resetKeepQueueForTests() {
  setKeepQueueActor(null);
}
