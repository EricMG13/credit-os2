const asked = new Map<string, Promise<Response>>();

export const LIBRARY_ADDRESS = "/connected/library";

export function snapshotAddress(folder?: string) {
  return `/connected/snapshot${folder === undefined ? "" : `?run=${encodeURIComponent(folder)}`}`;
}

function startAhead(address: string, signal?: AbortSignal) {
  const answer = fetch(address, signal ? { cache: "no-store", signal } : { cache: "no-store" });
  // A failure is reported to the page that takes this answer, not as an unhandled rejection.
  answer.catch(() => undefined);
  asked.set(address, answer);
  return answer;
}

/** Asks for what a page reads first while that page's code is still loading. */
export function askAhead(address: string): void {
  void startAhead(address);
}

/** Asks ahead and returns an eviction callback that aborts and drops this entry on chunk failure. */
export function trackAhead(address: string): () => void {
  const controller = new AbortController();
  const answer = startAhead(address, controller.signal);
  return () => {
    if (asked.get(address) === answer) {
      asked.delete(address);
      controller.abort();
    }
  };
}

/** The answer asked for ahead, taken once; any later request is made afresh. */
export function requestAhead(address: string, signal: AbortSignal) {
  const ahead = asked.get(address);
  asked.delete(address);
  return ahead ?? fetch(address, { cache: "no-store", signal });
}
