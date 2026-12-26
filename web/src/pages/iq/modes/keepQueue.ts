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

async function dispatch(item: PendingKeep) {
  let result: KeepItem;
  try {
    const receipt =
      item.targetNoteId === null
        ? await notesApi.keepToNewNote(item)
        : await notesApi.keepToExistingNote(item.targetNoteId, item);
    result = { ...item, status: "completed", receipt };
  } catch (failure) {
    result = settledFailure(item, failure);
  }
  if (items.includes(item)) publish(items.map((current) => (current === item ? result : current)));
}

export function enqueueKeep(request: KeepRequest, noteWritesEnabled?: boolean) {
  // Operation IDs are unique per actor on the server. A reused ID cannot be retargeted.
  if (
    noteWritesEnabled !== true ||
    items.some((item) => item.operationId === request.operationId)
  ) {
    return;
  }
  const item: PendingKeep = { ...request, status: "pending" };
  publish([...items, item]);
  return dispatch(item);
}

export function retryKeep(operationId: string, noteWritesEnabled?: boolean) {
  if (noteWritesEnabled !== true) return;
  const failed = items.find((item) => item.operationId === operationId);
  if (failed?.status !== "failed") return;
  const pending: PendingKeep = { ...failed, status: "pending" };
  publish(items.map((item) => (item === failed ? pending : item)));
  return dispatch(pending);
}

export function dismissItem(operationId: string) {
  const next = items.filter(
    (item) => item.operationId !== operationId || item.status === "pending",
  );
  if (next.length !== items.length) publish(next);
}

export function resetKeepQueueForTests() {
  publish([]);
}
