type FileLink = { label: string; href: string; sha256?: string };
type InFlightList = { promise: Promise<FileLink[]>; signal?: AbortSignal };

const NOT_LISTED = "The original model and calculation files could not be listed.";
const MAX_PRELOADED_LISTS = 20;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isUnknownArray(value: unknown): value is readonly unknown[] {
  return Array.isArray(value);
}

/**
 * Validates that an artifact href is a clean same-origin root-relative path without traversal,
 * backslashes, query/hash components, or control characters.
 */
export function safeArtifactHref(href: string | null | undefined): string | null {
  if (typeof href !== "string" || !href.startsWith("/") || href.startsWith("//")) return null;
  if (/[\u0000-\u001f\u007f\\?#]/u.test(href)) return null;
  const segments = href.slice(1).split("/");
  if (segments.length === 0) return null;
  try {
    const decoded = segments.map((part) => decodeURIComponent(part));
    if (
      decoded.some(
        (part) =>
          !part || part === "." || part === ".." || /[/\\?#\u0000-\u001f\u007f]/u.test(part),
      )
    ) {
      return null;
    }
    return `/${decoded.map(encodeURIComponent).join("/")}`;
  } catch {
    return null;
  }
}

// A published run's files do not change, so a bounded LRU of preloaded lists stays available.
const listed = new Map<string, FileLink[]>();
const inFlight = new Map<string, InFlightList>();

function rememberList(folder: string, files: FileLink[]) {
  listed.delete(folder);
  listed.set(folder, files);
  while (listed.size > MAX_PRELOADED_LISTS) {
    const oldest = listed.keys().next().value;
    if (oldest === undefined) break;
    listed.delete(oldest);
  }
}

async function requestArtifactList(folder: string, signal?: AbortSignal): Promise<FileLink[]> {
  const response = await fetch(`/connected/artifacts/${encodeURIComponent(folder)}`, { signal });
  if (!response.ok) throw new Error(NOT_LISTED);
  const data: unknown = await response.json();
  if (!isRecord(data) || !isUnknownArray(data.files)) throw new Error(NOT_LISTED);
  const files: FileLink[] = [];
  for (const item of data.files) {
    if (!isRecord(item)) {
      console.warn("Rejected malformed artifact entry.", item);
      continue;
    }
    const { label, href: rawHref, sha256 } = item;
    if (typeof label !== "string" || typeof rawHref !== "string") {
      console.warn("Rejected incomplete artifact entry.", item);
      continue;
    }
    const href = safeArtifactHref(rawHref);
    if (!href) {
      console.warn("Rejected unsafe artifact href.", rawHref);
      continue;
    }
    files.push(typeof sha256 === "string" ? { label, href, sha256 } : { label, href });
  }
  if (data.files.length > 0 && files.length === 0) {
    console.warn("All artifact links were rejected for run.", folder);
    throw new Error(NOT_LISTED);
  }
  return files;
}

/** Lists a run's model and calculation files, sharing any active in-flight request. */
export function fetchArtifactList(folder: string, signal?: AbortSignal): Promise<FileLink[]> {
  const active = inFlight.get(folder);
  if (active && !active.signal?.aborted) return active.promise;
  const entry: InFlightList = { promise: Promise.resolve([]), signal };
  const request = requestArtifactList(folder, signal).finally(() => {
    if (inFlight.get(folder) === entry) inFlight.delete(folder);
  });
  entry.promise = request;
  inFlight.set(folder, entry);
  return request;
}

/**
 * Reads a run's file list ahead of the Evidence page, so a block that opens with the page draws
 * the list in its first render instead of growing when the list arrives.
 */
export async function preloadArtifactList(folder: string, signal?: AbortSignal) {
  const cached = listed.get(folder);
  if (cached) {
    rememberList(folder, cached);
    return;
  }
  const files = await fetchArtifactList(folder, signal);
  if (!signal?.aborted) rememberList(folder, files);
}

/** The run's file list if it was preloaded. */
export function preloadedArtifactList(folder: string) {
  return listed.get(folder);
}
