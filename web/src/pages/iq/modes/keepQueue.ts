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
const completed = new Set<string>();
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
  publish([]);
}

const answerKey = ({ sourceSessionId, sourceMessageId, targetNoteId }: KeepRequest) =>
  JSON.stringify([sourceSessionId, sourceMessageId, targetNoteId]);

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

async function dispatch(item: PendingKeep, generation: number, retry: boolean) {
  if (generation !== epoch) return;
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
    if (generation !== epoch) return;
    if (sent.targetNoteId !== null) {
      const target = sent.targetNoteId;
      latestRevByNote.set(target, Math.max(latestRevByNote.get(target) ?? 0, receipt.note.rev));
    }
    completed.add(answerKey(sent));
    result = { ...sent, status: "completed", receipt };
  } catch (failure) {
    if (generation !== epoch) return;
    result = settledFailure(sent, failure);
  }
  publish(items.map((current) => (current === item ? result : current)));
  return result;
}

function schedule(item: PendingKeep, retry = false) {
  const generation = epoch;
  const target = item.targetNoteId;
  if (target === null) return dispatch(item, generation, retry);
  const previous = lanes.get(target);
  // A failed prior keep must not stall or leak the lane for later keeps on the same note.
  const next = previous
    ? previous.catch(() => undefined).then(() => dispatch(item, generation, retry))
    : dispatch(item, generation, retry);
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
