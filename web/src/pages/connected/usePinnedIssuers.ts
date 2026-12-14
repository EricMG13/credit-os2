import { useCallback, useMemo, useRef, useState } from "react";
import type { LibraryReply } from "./libraryTable/adapter";
import { CoverageHttpError, watchlistBody, watchlistsApi } from "./workbench/workbenchApi";

type PinList = NonNullable<LibraryReply["watchlists"]>[number];
type Options = {
  watchlists: LibraryReply["watchlists"];
  readOnly: boolean;
  preview: boolean;
};
type Intent = "pin" | "unpin";

const NAME = "Pinned issuers";
const findPinnedWatchlists = (watchlists: Options["watchlists"]) =>
  (watchlists ?? []).filter(
    ({ name, kind, shared, deskDefault, preset }) =>
      name === NAME && kind === "issuers" && !shared && !deskDefault && !preset,
  );

const orderedKeys = (matches: PinList[]) => [...new Set(matches.flatMap(({ items }) => items))];
const isConflict = (error: unknown) =>
  error instanceof CoverageHttpError && error.status === 409 && error.code === "revision_conflict";

async function reloadPins() {
  const watchlists = await watchlistsApi.list();
  if (watchlists === null) {
    throw new CoverageHttpError(404, "not_available", "Watchlists are unavailable here.");
  }
  return findPinnedWatchlists(watchlists);
}

function savePins(
  matches: PinList[],
  key: string,
  intent: Intent,
  showOptimistic: (items: string[]) => void,
) {
  const [primary] = matches;
  const items = orderedKeys(matches).filter((item) => item !== key);
  if (intent === "pin") items.unshift(key);
  if (!primary && items.length === 0) return null;
  if (primary && primary.revision === undefined) {
    throw new Error("Watchlist revision could not be read.");
  }
  if (items.length > 2000) throw new Error("Watchlists hold at most 2,000 items.");
  if (items.some((item) => Array.from(item).length > 120)) {
    throw new Error("Each item must be at most 120 characters.");
  }
  const body = watchlistBody(
    { name: NAME, kind: "issuers", items, shared: false },
    primary?.revision,
  );
  if (new TextEncoder().encode(body).byteLength > 65_536) {
    throw new Error(
      "Watchlist request exceeds the 65,536-byte limit. Remove some items and retry.",
    );
  }
  showOptimistic(items);
  return watchlistsApi.save(body, primary?.id);
}

async function removeDuplicates(duplicates: PinList[]) {
  let error: string | null = null;
  for (const { id } of duplicates) {
    try {
      await watchlistsApi.remove(id);
    } catch (cause) {
      if (cause instanceof CoverageHttpError && cause.status === 404) continue;
      error = "Pinned issuers were saved, but duplicate watchlists could not be removed.";
    }
  }
  return error;
}

type WriteState = {
  // undefined follows the Library reply. An empty array is a confirmed absence.
  saved?: PinList[];
  optimistic?: string[];
  status: "idle" | "pending" | "unavailable";
  error: string | null;
};

export function usePinnedIssuers({ watchlists, readOnly, preview }: Options) {
  const hydrated = useMemo(() => findPinnedWatchlists(watchlists), [watchlists]);
  const [state, setState] = useState<WriteState>({ status: "idle", error: null });
  // A second call may arrive before React commits the first call's state.
  const current = useRef(state);
  const update = useCallback((patch: Partial<WriteState>) => {
    current.current = { ...current.current, ...patch };
    setState(current.current);
  }, []);
  const matches = state.saved ?? hydrated;
  const confirmedKeys = useMemo(() => orderedKeys(matches), [matches]);
  const pinnedKeys = state.optimistic ?? confirmedKeys;
  const isPinned = useCallback((key: string) => pinnedKeys.includes(key), [pinnedKeys]);
  // Keep the Library filter on the confirmed membership while the row button is optimistic.
  const confirmedWatchlists = useMemo(() => {
    if (state.saved === undefined && hydrated.length < 2) return watchlists;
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
  }, [confirmedKeys, hydrated, matches, state.saved, watchlists]);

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
        const [primary] = matches;
        if (primary && primary.revision === undefined) {
          matches = await reloadPins();
          update({ saved: matches });
        }
        let written: PinList | null;
        try {
          written = await savePins(matches, key, intent, showOptimistic);
        } catch (error) {
          if (!isConflict(error)) throw error;
          matches = await reloadPins();
          update({ saved: matches, optimistic: undefined });
          written = await savePins(matches, key, intent, showOptimistic);
        }
        update({ saved: written ? [written] : [], optimistic: undefined });
        const error = matches.length > 1 ? await removeDuplicates(matches.slice(1)) : null;
        update({ status: "idle", error });
        return true;
      } catch (error) {
        const unavailable =
          error instanceof CoverageHttpError && (error.status === 401 || error.status === 404);
        update({
          optimistic: undefined,
          status: unavailable ? "unavailable" : "idle",
          error: error instanceof Error ? error.message : "Pinned issuers could not be saved.",
        });
        return false;
      }
    },
    [hydrated, preview, readOnly, update],
  );

  return {
    watchlists: confirmedWatchlists,
    pinnedKeys,
    canPin: !readOnly && !preview && state.status !== "unavailable",
    pending: state.status === "pending",
    error: state.error,
    unavailable: state.status === "unavailable",
    isPinned,
    pin: useCallback((key: string) => mutate(key, "pin"), [mutate]),
    unpin: useCallback((key: string) => mutate(key, "unpin"), [mutate]),
    toggle: useCallback((key: string) => mutate(key, "toggle"), [mutate]),
    clearError: useCallback(() => {
      update({ error: null });
    }, [update]),
  };
}
