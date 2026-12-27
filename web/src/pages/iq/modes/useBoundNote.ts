import { useLayoutEffect, useRef, useState } from "react";
import { RequestError } from "../../connected/api";
import {
  notesApi,
  type NoteOperationReceipt,
  type StartBoundNoteInput,
} from "../../connected/api/notesApi";

export function useBoundNote(
  enabled: boolean,
  onCreated?: (receipt: NoteOperationReceipt) => void,
) {
  const attempt = useRef<StartBoundNoteInput>(undefined);
  const inFlight = useRef(false);
  const generation = useRef(0);
  const [state, setState] = useState<"ready" | "pending" | "failed" | "rejected" | "created">(
    "ready",
  );
  useLayoutEffect(
    () => () => {
      generation.current += 1;
    },
    [],
  );

  async function start(fields: Omit<StartBoundNoteInput, "operationId"> = {}) {
    if (!enabled || inFlight.current) return;
    const token = generation.current;
    const input = (attempt.current ??= { ...fields, operationId: crypto.randomUUID() });
    inFlight.current = true;
    setState("pending");
    let receipt: NoteOperationReceipt;
    try {
      receipt = await notesApi.startBoundNote(input);
    } catch (failure) {
      if (token !== generation.current) return;
      const status = failure instanceof RequestError ? failure.status : undefined;
      const rejected = status !== undefined && status >= 400 && status < 500;
      if (rejected) attempt.current = undefined;
      else console.warn("Bound research note could not be confirmed", status);
      setState(rejected ? "rejected" : "failed");
      return;
    } finally {
      inFlight.current = false;
    }
    if (token !== generation.current) return;
    attempt.current = undefined;
    setState("created");
    onCreated?.(receipt);
  }
  return { state, start };
}
