import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { LibraryReply } from "./libraryTable/adapter";
import {
  CoverageHttpError,
  useSaveCapability,
  watchlistBody,
  watchlistsApi,
  type SaveRevision,
} from "./workbench/workbenchApi";

type PinList = NonNullable<LibraryReply["watchlists"]>[number] & SaveRevision;
type Options = {
  watchlists: LibraryReply["watchlists"];
  readOnly: boolean;
  preview: boolean;
  saveAuthority?: boolean;
};
type Intent = "pin" | "unpin";

const NAME = "Pinned issuers";
const DUPLICATE_ERROR = "Pinned issuers were saved, but duplicate watchlists could not be removed.";
const SAVE_FALLBACK = "Pinned issuers could not be saved; previous order restored.";
const UNAVAILABLE_ERROR = "Pinned issuers are unavailable here.";
const COVERAGE_FALLBACKS = new Set([
  "",
  "Coverage could not be loaded.",
  "Coverage snapshot expired. Refresh to continue.",
  "Coverage is busy. Retry shortly.",
  "Watchlists are unavailable here.",
]);
const findPinnedWatchlists = (watchlists: Options["watchlists"]): PinList[] =>
  (watchlists ?? []).filter(
    ({ name, kind, shared, deskDefault, preset }) =>
      name === NAME && kind === "issuers" && !shared && !deskDefault && !preset,
  );

class PinRuleError extends Error {}

const orderedKeys = (matches: PinList[]) => [...new Set(matches.flatMap(({ items }) => items))];
const isConflict = (error: unknown) =>
  error instanceof CoverageHttpError && error.status === 409 && error.code === "revision_conflict";
const isNotFound = (error: unknown) =>
  error instanceof CoverageHttpError && error.status === 404 && error.code === "not_found";

async function reloadPins(saveAuthorityRef: { current: boolean }) {
  const collection = await watchlistsApi.listCollection();
  if (collection === null) {
    throw new CoverageHttpError(404, "not_available", UNAVAILABLE_ERROR);
  }
  saveAuthorityRef.current = collection.saveAuthority;
  return findPinnedWatchlists(collection.items);
}

function buildWatchlistBody(items: string[], primary?: PinList, saveAuthority = false) {
  if (items.length > 2000) throw new PinRuleError("Watchlists hold at most 2,000 items.");
  if (items.some((item) => Array.from(item).length > 120)) {
    throw new PinRuleError("Each item must be at most 120 characters.");
  }
  const body = watchlistBody(
    { name: NAME, kind: "issuers", items, shared: false },
    saveAuthority ? primary?.revisionToken : primary?.revision,
  );
  if (new TextEncoder().encode(body).byteLength > 65_536) {
    throw new PinRuleError(
      "Watchlist request exceeds the 65,536-byte limit. Remove some items and retry.",
    );
  }
  return body;
}

async function savePins(
  matches: PinList[],
  key: string,
  intent: Intent,
  showOptimistic: (items: string[]) => void,
  capability: ReturnType<typeof useSaveCapability>,
  saveAuthority: boolean,
) {
  const [primary] = matches;
  const items = orderedKeys(matches).filter((item) => item !== key);
  if (intent === "pin") items.unshift(key);
  if (!primary && items.length === 0) return null;
  if (
    primary &&
    (saveAuthority ? primary.revisionToken === undefined : primary.revision === undefined)
  ) {
    throw new Error("Watchlist revision could not be read.");
  }
  const body = buildWatchlistBody(items, primary, saveAuthority);
  showOptimistic(items);
  const op = !primary && saveAuthority ? await capability.get() : undefined;
  return watchlistsApi.save(body, primary?.id, op);
}

async function removeDuplicates(duplicates: PinList[]) {
  let error: string | null = null;
  for (const { id } of duplicates) {
    try {
      await watchlistsApi.remove(id);
    } catch (cause) {
      if (isNotFound(cause)) continue;
      error = DUPLICATE_ERROR;
    }
  }
  return error;
}

function collectAdditions(currentPrimary: PinList, extras: PinList[], before: PinList[]) {
  const seen = new Set(currentPrimary.items);
  const additions: string[] = [];
  for (const dup of extras) {
    const prev = before.find((l) => l.id === dup.id);
    for (const item of dup.items) {
      if (!seen.has(item) && (!prev || !prev.items.includes(item))) {
        seen.add(item);
        additions.push(item);
      }
    }
  }
  return additions;
}

async function reconcileDuplicates(
  written: PinList,
  before: PinList[],
  saveAuthorityRef: { current: boolean },
): Promise<{ saved: PinList[]; error: string | null }> {
  let latest: PinList[];
  try {
    latest = await reloadPins(saveAuthorityRef);
  } catch {
    // Primary write succeeded; preserve it and report cleanup error without deleting duplicates.
    return { saved: [written], error: DUPLICATE_ERROR };
  }
  const currentPrimary = latest.find((l) => l.id === written.id);
  if (!currentPrimary) {
    return { saved: latest, error: latest.length ? DUPLICATE_ERROR : null };
  }
  const extras = latest.filter((l) => l.id !== currentPrimary.id);
  const additions = collectAdditions(currentPrimary, extras, before);
  let targetPrimary = currentPrimary;
  if (additions.length > 0) {
    try {
      const body = buildWatchlistBody(
        [...currentPrimary.items, ...additions],
        currentPrimary,
        saveAuthorityRef.current,
      );
      targetPrimary = await watchlistsApi.save(body, currentPrimary.id);
    } catch {
      // Abort DELETEs if concurrent additions could not be merged into the primary list.
      return { saved: [currentPrimary, ...extras], error: DUPLICATE_ERROR };
    }
  }
  const error = await removeDuplicates(extras);
  return { saved: [targetPrimary], error };
}

function formatSaveError(error: unknown): string {
  if (error instanceof PinRuleError) return error.message;
  if (error instanceof CoverageHttpError) {
    if (error.code === "not_found") {
      return "Pinned issuers could not be saved because the list no longer exists.";
    }
    if (error.code === "not_available") return UNAVAILABLE_ERROR;
    if (!error.code || COVERAGE_FALLBACKS.has(error.message.trim())) {
      if (error.status === 401) return "Sign in to save pinned issuers.";
      if (error.status === 404) return UNAVAILABLE_ERROR;
      return SAVE_FALLBACK;
    }
    return error.message;
  }
  return SAVE_FALLBACK;
}

type WriteState = {
  // undefined follows the Library reply. An empty array is a confirmed absence.
  saved?: PinList[];
  optimistic?: string[];
  status: "idle" | "pending" | "unavailable";
  error: string | null;
};

export function usePinnedIssuers({ watchlists, readOnly, preview, saveAuthority }: Options) {
  const capability = useSaveCapability("watchlists");
  const saveAuthorityRef = useRef(Boolean(saveAuthority));
  const hydrated = useMemo(() => findPinnedWatchlists(watchlists), [watchlists]);
  const [prevWatchlists, setPrevWatchlists] = useState(watchlists);
  const [state, setState] = useState<WriteState>({ status: "idle", error: null });
  let effectiveState = state;
  if (prevWatchlists !== watchlists && state.status !== "pending") {
    setPrevWatchlists(watchlists);
    effectiveState = {
      status: state.status === "unavailable" ? "idle" : state.status,
      error: null,
    };
    setState(effectiveState);
  }
  const latestWatchlists = useRef(watchlists);
  useLayoutEffect(() => {
    latestWatchlists.current = watchlists;
  }, [watchlists]);
  // A second call may arrive before React commits the first call's state.
  const current = useRef(state);
  useLayoutEffect(() => {
    if (current.current.status !== "pending" || state.status === "pending") {
      current.current = state;
    }
  }, [state]);
  useLayoutEffect(() => {
    if (current.current.status !== "pending") {
      saveAuthorityRef.current = Boolean(saveAuthority);
    }
  }, [saveAuthority, watchlists]);
  const update = useCallback((patch: Partial<WriteState>) => {
    const prev = current.current;
    const next = { ...prev, ...patch };
    current.current = next;
    setState(next);
    if (next.saved !== prev.saved) {
      setPrevWatchlists(latestWatchlists.current);
    }
  }, []);
  const matches = effectiveState.saved ?? hydrated;
  const confirmedKeys = useMemo(() => orderedKeys(matches), [matches]);
  const pinnedKeys = effectiveState.optimistic ?? confirmedKeys;
  const isPinned = useCallback((key: string) => pinnedKeys.includes(key), [pinnedKeys]);
  // Keep the Library filter on the confirmed membership while the row button is optimistic.
  const confirmedWatchlists = useMemo(() => {
    if (effectiveState.saved === undefined && hydrated.length < 2) return watchlists;
    const [primary] = matches;
    const consolidated =
      primary && matches.length > 1
        ? { ...primary, items: confirmedKeys, issuerKeys: confirmedKeys }
        : primary;
    const firstHydrated = hydrated[0];
    const lists = (watchlists ?? []).flatMap((list) => {
      if (list === firstHydrated) return consolidated ? [consolidated] : [];
      return hydrated.includes(list) || list.id === consolidated?.id ? [] : [list];
    });
    if (!firstHydrated && consolidated) lists.push(consolidated);
    return lists;
  }, [confirmedKeys, effectiveState.saved, hydrated, matches, watchlists]);

  const mutate = useCallback(
    async (key: string, action: Intent | "toggle"): Promise<boolean> => {
      const { saved, status } = current.current;
      if (readOnly || preview || status !== "idle") return false;
      let matches = saved ?? hydrated;
      const intent =
        action === "toggle"
          ? matches.some(({ items }) => items.includes(key))
            ? "unpin"
            : "pin"
          : action;
      update({ status: "pending", error: null });
      const showOptimistic = (items: string[]) => {
        update({ optimistic: items });
      };
      try {
        const [initialPrimary] = matches;
        if (intent === "pin" && saveAuthorityRef.current && capability.started()) matches = [];
        else if (
          !initialPrimary ||
          (saveAuthorityRef.current
            ? initialPrimary.revisionToken === undefined
            : initialPrimary.revision === undefined)
        ) {
          if (intent === "pin") {
            if (Array.from(key).length > 120) {
              throw new PinRuleError("Each item must be at most 120 characters.");
            }
            if (!initialPrimary) showOptimistic([key]);
          }
          matches = await reloadPins(saveAuthorityRef);
          update({ saved: matches });
        }
        let written: PinList | null;
        try {
          written = await savePins(
            matches,
            key,
            intent,
            showOptimistic,
            capability,
            saveAuthorityRef.current,
          );
        } catch (error) {
          if (!isConflict(error) && !isNotFound(error)) throw error;
          matches = await reloadPins(saveAuthorityRef);
          update({ saved: matches, optimistic: undefined });
          written = await savePins(
            matches,
            key,
            intent,
            showOptimistic,
            capability,
            saveAuthorityRef.current,
          );
        }
        if (written && saveAuthorityRef.current) capability.clear();
        if (written && matches.length > 1) {
          const reconciled = await reconcileDuplicates(written, matches, saveAuthorityRef);
          update({
            saved: reconciled.saved,
            optimistic: undefined,
            status: "idle",
            error: reconciled.error,
          });
        } else {
          update({
            saved: written ? [written] : [],
            optimistic: undefined,
            status: "idle",
            error: null,
          });
        }
        return true;
      } catch (error) {
        if (isConflict(error) && saveAuthorityRef.current) capability.clear();
        const unavailable =
          error instanceof CoverageHttpError &&
          (error.status === 401 || (error.status === 404 && error.code !== "not_found"));
        update({
          optimistic: undefined,
          status: unavailable ? "unavailable" : "idle",
          error: formatSaveError(error),
        });
        return false;
      }
    },
    [capability, hydrated, preview, readOnly, update],
  );

  return {
    watchlists: confirmedWatchlists,
    pinnedKeys,
    canPin: !readOnly && !preview && effectiveState.status !== "unavailable",
    pending: effectiveState.status === "pending",
    error: effectiveState.error,
    unavailable: effectiveState.status === "unavailable",
    isPinned,
    pin: useCallback((key: string) => mutate(key, "pin"), [mutate]),
    unpin: useCallback((key: string) => mutate(key, "unpin"), [mutate]),
    toggle: useCallback((key: string) => mutate(key, "toggle"), [mutate]),
    clearError: useCallback(() => {
      update({ error: null });
    }, [update]),
  };
}
