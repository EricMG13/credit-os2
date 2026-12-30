import { useCallback, useEffect, useRef, useState } from "react";

/** A request that never reached the service: the browser's own TypeError (Chrome "Failed to
 * fetch", Firefox "NetworkError when attempting to fetch resource.", Safari "Load failed"). */
export function isUnreachable(error: unknown) {
  return (
    error instanceof TypeError && /failed to fetch|networkerror|load failed/i.test(error.message)
  );
}

/** The generic sentence for a request that failed without a message of its own. */
export const REQUEST_FAILED = "The request failed. Try again.";

export function errorText(error: unknown) {
  if (isUnreachable(error))
    return "The service cannot be reached. Try again, or ask whoever runs the service to check it.";
  return error instanceof Error ? error.message : REQUEST_FAILED;
}

/** A service message as one sentence: it starts with a capital and ends with a full stop. */
export function asSentence(text: string) {
  const trimmed = text.trim();
  if (!trimmed) return trimmed;
  const capitalised = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(capitalised) ? capitalised : `${capitalised}.`;
}

export function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  options?: {
    keepPreviousValue?: boolean;
    clearOnRetry?: boolean;
    onError?: (failure: unknown) => void;
  },
) {
  const keepPreviousValue = options?.keepPreviousValue ?? false;
  const { clearOnRetry = false, onError } = options ?? {};
  const [prevLoad, setPrevLoad] = useState(() => load);
  const [value, setValue] = useState<T | undefined>(undefined);
  const [error, setError] = useState("");
  const [unreachable, setUnreachable] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const active = useRef<AbortController | null>(null);

  const loadChanged = prevLoad !== load;
  if (loadChanged) {
    setPrevLoad(() => load);
    if (!keepPreviousValue) setValue(undefined);
    setError("");
    setUnreachable(false);
  }

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    load(controller.signal).then(
      (result) => {
        if (!controller.signal.aborted) {
          setValue(result);
          setError("");
          setUnreachable(false);
        }
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        setError(errorText(failure));
        setUnreachable(isUnreachable(failure));
        onError?.(failure);
      },
    );
    return () => {
      if (active.current === controller) active.current = null;
      controller.abort();
    };
  }, [load, attempt, onError]);

  const retry = useCallback(() => {
    active.current?.abort();
    if (clearOnRetry) setValue(undefined);
    setError("");
    setUnreachable(false);
    setAttempt((count) => count + 1);
  }, [clearOnRetry]);

  return {
    value: loadChanged && !keepPreviousValue ? undefined : value,
    error: loadChanged ? "" : error,
    unreachable: loadChanged ? false : unreachable,
    retry,
  };
}
