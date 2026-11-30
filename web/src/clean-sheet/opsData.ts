import { useEffect, useState } from "react";
import type { Activity } from "../pages/connected/api";

export type WorkspaceStats = {
  loaded: boolean;
  publishedCount: number | null;
  activeRuns: number | null;
  waitingRuns: number | null;
  endedRuns: number | null;
  updated: string | null;
};

type LibrarySummary = { catalogue: { real: unknown[] } };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLibrarySummary(value: unknown): value is LibrarySummary {
  return isRecord(value) && isRecord(value.catalogue) && Array.isArray(value.catalogue.real);
}

function isActivityPayload(value: unknown): value is Activity {
  return (
    isRecord(value) &&
    typeof value.updated === "string" &&
    Array.isArray(value.runs) &&
    (value.ended === undefined || value.ended === null || Array.isArray(value.ended))
  );
}

/**
 * Fetches JSON with explicit shape validation and documented fail-open logging so unmocked test
 * stubs or transient backend outages never crash executive summary strips.
 */
async function fetchJsonSafe<T>(
  path: string,
  signal: AbortSignal,
  guard: (value: unknown) => value is T,
): Promise<T | null> {
  try {
    const response = await fetch(path, { cache: "no-store", signal });
    if (!response.ok) {
      console.warn(`Clean-sheet ops read ${path} returned HTTP ${String(response.status)}`);
      return null;
    }
    const payload: unknown = await response.json();
    if (!guard(payload)) {
      console.warn(`Clean-sheet ops read ${path} returned unexpected payload shape`);
      return null;
    }
    return payload;
  } catch (error: unknown) {
    if (signal.aborted || (error instanceof DOMException && error.name === "AbortError")) {
      return null;
    }
    console.warn(`Clean-sheet ops read ${path} failed; degrading gracefully`, error);
    return null;
  }
}

export function useWorkspaceStats(includeActivity = true): WorkspaceStats {
  const [stats, setStats] = useState<WorkspaceStats>({
    loaded: false,
    publishedCount: null,
    activeRuns: null,
    waitingRuns: null,
    endedRuns: null,
    updated: null,
  });

  useEffect(() => {
    const controller = new AbortController();
    const read = async () => {
      const [library, activity] = await Promise.all([
        fetchJsonSafe("/connected/library", controller.signal, isLibrarySummary),
        includeActivity
          ? fetchJsonSafe("/connected/activity", controller.signal, isActivityPayload)
          : Promise.resolve(null),
      ]);
      if (controller.signal.aborted) return;
      const running = activity
        ? activity.runs.filter((run) => run.status === "running").length
        : null;
      const waiting = activity
        ? activity.runs.filter((run) => run.status === "queued").length
        : null;
      const ended = activity
        ? Math.max(activity.ended_total ?? 0, activity.ended?.length ?? 0)
        : null;
      setStats({
        loaded: true,
        publishedCount: library ? library.catalogue.real.length : null,
        activeRuns: running,
        waitingRuns: waiting,
        endedRuns: ended,
        updated: activity?.updated ?? null,
      });
    };
    void read();
    return () => {
      controller.abort();
    };
  }, [includeActivity]);

  return stats;
}

export function formatCapUsd(raw: string | undefined): string {
  if (!raw || !/^\d+(?:\.\d+)?$/.test(raw.trim())) return "Unavailable";
  const value = Number(raw);
  return Number.isFinite(value) ? `USD ${value.toFixed(2)}` : "Unavailable";
}
