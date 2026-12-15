type FileLink = { label: string; href: string; sha256?: string };
type RawFileLink = { label?: unknown; href?: unknown; sha256?: unknown };

const NOT_LISTED = "The original model and calculation files could not be listed.";
const MAX_PRELOADED_LISTS = 20;

function cacheKey(folder: string) {
  const trimmed = folder.trim();
  try {
    return decodeURIComponent(trimmed);
  } catch {
    return trimmed;
  }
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

/** Lists a run's model and calculation files. */
export async function fetchArtifactList(folder: string, signal?: AbortSignal) {
  const key = cacheKey(folder);
  const response = await fetch(`/connected/artifacts/${encodeURIComponent(key)}`, { signal });
  if (!response.ok) throw new Error(NOT_LISTED);
  const data = (await response.json()) as {
    files?: readonly (RawFileLink | null | undefined)[];
  };
  if (!Array.isArray(data.files)) throw new Error(NOT_LISTED);
  return data.files.flatMap((item): FileLink[] => {
    if (typeof item !== "object" || item === null) return [];
    if (typeof item.label !== "string" || typeof item.href !== "string") return [];
    const href = safeArtifactHref(item.href);
    if (!href) return [];
    return [
      typeof item.sha256 === "string"
        ? { label: item.label, href, sha256: item.sha256 }
        : { label: item.label, href },
    ];
  });
}

// A published run's files do not change, so a bounded LRU of preloaded lists stays available.
const listed = new Map<string, FileLink[]>();

function rememberList(key: string, files: FileLink[]) {
  listed.delete(key);
  listed.set(key, files);
  while (listed.size > MAX_PRELOADED_LISTS) {
    const oldest = listed.keys().next().value;
    if (oldest === undefined) break;
    listed.delete(oldest);
  }
}

/**
 * Reads a run's file list ahead of the Evidence page, so a block that opens with the page draws
 * the list in its first render instead of growing when the list arrives.
 */
export async function preloadArtifactList(folder: string, signal?: AbortSignal) {
  const key = cacheKey(folder);
  const files = await fetchArtifactList(key, signal);
  if (!signal?.aborted) rememberList(key, files);
}

/** The run's file list if it was preloaded. */
export function preloadedArtifactList(folder: string) {
  return listed.get(cacheKey(folder));
}
