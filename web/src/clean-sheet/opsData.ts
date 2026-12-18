import { isActivity, type Activity } from "../pages/connected/api";
import { useResource } from "../pages/connected/useResource";

type LibrarySummary = { catalogue: { real: unknown[] } };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLibrarySummary(value: unknown): value is LibrarySummary {
  return isRecord(value) && isRecord(value.catalogue) && Array.isArray(value.catalogue.real);
}

function isActivityPayload(value: unknown): value is Activity {
  return isRecord(value) && typeof value.updated === "string" && isActivity(value);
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

const readLibrary = (signal: AbortSignal) =>
  fetchJsonSafe("/connected/library", signal, isLibrarySummary);
const readActivity = (signal: AbortSignal) =>
  fetchJsonSafe("/connected/activity", signal, isActivityPayload);
const skipActivity = () => Promise.resolve(undefined);

function endedRunCount(activity: Activity | null | undefined) {
  if (activity == null) return activity;
  const total = activity.ended_total;
  // The ended array is capped. Only the service's total can support a full count.
  return typeof total === "number" &&
    Number.isSafeInteger(total) &&
    total >= (activity.ended?.length ?? 0)
    ? total
    : null;
}

export function useWorkspaceStats(includeActivity = true) {
  const { value: library } = useResource(readLibrary);
  const { value: activity } = useResource<Activity | null | undefined>(
    includeActivity ? readActivity : skipActivity,
  );
  const updated = activity?.updated;

  // Each read settles independently. Undefined is pending and null is unavailable.
  return {
    publishedCount: library && library.catalogue.real.length,
    activeRuns: activity && activity.runs.filter((run) => run.status === "running").length,
    waitingRuns: activity && activity.runs.filter((run) => run.status === "queued").length,
    endedRuns: endedRunCount(activity),
    activityUnavailable: activity === null,
    updated: updated && Number.isFinite(Date.parse(updated)) ? updated : null,
  };
}
