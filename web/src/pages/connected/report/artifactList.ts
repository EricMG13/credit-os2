export type FileLink = { label: string; href: string; sha256?: string };

export const NOT_LISTED = "The original model and calculation files could not be listed.";

/** Lists a run's model and calculation files. */
export async function fetchArtifactList(folder: string, signal?: AbortSignal) {
  const response = await fetch(`/connected/artifacts/${encodeURIComponent(folder)}`, { signal });
  if (!response.ok) throw new Error(NOT_LISTED);
  const data = (await response.json()) as { files?: FileLink[] };
  if (!Array.isArray(data.files)) throw new Error(NOT_LISTED);
  return data.files;
}

// A published run's files do not change, so a list read once stays the run's list.
const listed = new Map<string, FileLink[]>();

/**
 * Reads a run's file list ahead of the Evidence page, so a block that opens with the page draws
 * the list in its first render instead of growing when the list arrives.
 */
export async function preloadArtifactList(folder: string) {
  listed.set(folder, await fetchArtifactList(folder));
}

/** The run's file list if it was preloaded. */
export function preloadedArtifactList(folder: string) {
  return listed.get(folder);
}
