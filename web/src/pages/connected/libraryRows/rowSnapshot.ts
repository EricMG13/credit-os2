import { useCallback, useEffect, useRef } from "react";
import { getSnapshot, type Snapshot } from "../publishedReport";

/**
 * The shelf's scoped reports, each read at most once while its request stands, so the next-event
 * reads of every row share one request per report. A failed read is dropped from this cache; the
 * next-event reads (`useNextEvents`) do not ask for it again, so it stays "Dates unavailable".
 */
export function useScopedSnapshots() {
  const cache = useRef(new Map<string, Promise<Snapshot | null>>());
  const life = useRef<AbortController | null>(null);
  useEffect(() => {
    const own = new AbortController();
    life.current = own;
    return () => {
      own.abort();
    };
  }, []);
  return useCallback((folder: string) => {
    const known = cache.current.get(folder);
    if (known) return known;
    const read = getSnapshot((life.current ?? new AbortController()).signal, folder);
    cache.current.set(folder, read);
    read.catch(() => {
      cache.current.delete(folder);
    });
    return read;
  }, []);
}

export type LoadSnapshot = ReturnType<typeof useScopedSnapshots>;
