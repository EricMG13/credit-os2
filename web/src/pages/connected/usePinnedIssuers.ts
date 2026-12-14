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
const findPinnedWatchlist = (watchlists: Options["watchlists"]) =>
  watchlists?.find(
    ({ name, kind, shared, deskDefault, preset }) =>
      name === NAME && kind === "issuers" && !shared && !deskDefault && !preset,
  ) ?? null;

const orderedKeys = (list: PinList | null) => [...new Set(list?.items)];
const isConflict = (error: unknown) =>
  error instanceof CoverageHttpError && error.status === 409 && error.code === "revision_conflict";

async function reloadPins() {
  const watchlists = await watchlistsApi.list();
  if (watchlists === null) {
    throw new CoverageHttpError(404, "not_available", "Watchlists are unavailable here.");
  }
  return findPinnedWatchlist(watchlists);
}

function savePins(
  list: PinList | null,
  key: string,
  intent: Intent,
  showOptimistic: (items: string[]) => void,
) {
  const items = orderedKeys(list).filter((item) => item !== key);
  if (intent === "pin") items.unshift(key);
  if (list === null && items.length === 0) return null;
  if (list && list.revision === undefined) throw new Error("Watchlist revision could not be read.");
  if (items.length > 2000) throw new Error("Watchlists hold at most 2,000 items.");
  if (items.some((item) => Array.from(item).length > 120)) {
    throw new Error("Each item must be at most 120 characters.");
  }
  const body = watchlistBody({ name: NAME, kind: "issuers", items, shared: false }, list?.revision);
  if (new TextEncoder().encode(body).byteLength > 65_536) {
    throw new Error(
      "Watchlist request exceeds the 65,536-byte limit. Remove some items and retry.",
    );
  }
  showOptimistic(items);
  return watchlistsApi.save(body, list?.id);
}

type WriteState = {
  // undefined follows the Library reply. null means a reload found no private pin list.
  saved?: PinList | null;
  optimistic?: string[];
  status: "idle" | "pending" | "unavailable";
  error: string | null;
};

export function usePinnedIssuers({ watchlists, readOnly, preview }: Options) {
  const hydrated = findPinnedWatchlist(watchlists);
  const [state, setState] = useState<WriteState>({ status: "idle", error: null });
  // A second call may arrive before React commits the first call's state.
  const current = useRef(state);
  const update = useCallback((patch: Partial<WriteState>) => {
    current.current = { ...current.current, ...patch };
    setState(current.current);
  }, []);
  const watchlist = state.saved === undefined ? hydrated : state.saved;
  const pinnedKeys = useMemo(
    () => state.optimistic ?? orderedKeys(watchlist),
    [state.optimistic, watchlist],
  );
  const isPinned = useCallback((key: string) => pinnedKeys.includes(key), [pinnedKeys]);
  // Keep the Library filter on the confirmed membership while the row button is optimistic.
  const confirmedWatchlists = useMemo(() => {
    if (state.saved === undefined) return watchlists;
    const saved = state.saved;
    const lists = (watchlists ?? []).flatMap((list) => {
      if (list === hydrated) return saved ? [saved] : [];
      return list.id === saved?.id ? [] : [list];
    });
    if (!hydrated && saved) lists.push(saved);
    return lists;
  }, [hydrated, state.saved, watchlists]);

  const mutate = useCallback(
    async (key: string, action: Intent | "toggle"): Promise<boolean> => {
      const { saved, status } = current.current;
      if (readOnly || preview || status !== "idle") return false;
      let list = saved === undefined ? hydrated : saved;
      const intent = action === "toggle" ? (list?.items.includes(key) ? "unpin" : "pin") : action;
      update({ status: "pending", error: null });
      const showOptimistic = (items: string[]) => {
        update({ optimistic: items });
      };
      try {
        if (list && list.revision === undefined) {
          list = await reloadPins();
          update({ saved: list });
        }
        let written: PinList | null;
        try {
          written = await savePins(list, key, intent, showOptimistic);
        } catch (error) {
          if (!isConflict(error)) throw error;
          list = await reloadPins();
          update({ saved: list, optimistic: undefined });
          written = await savePins(list, key, intent, showOptimistic);
        }
        update({ saved: written, optimistic: undefined, status: "idle" });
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
    pin: (key: string) => mutate(key, "pin"),
    unpin: (key: string) => mutate(key, "unpin"),
    toggle: useCallback((key: string) => mutate(key, "toggle"), [mutate]),
    clearError: () => {
      update({ error: null });
    },
  };
}
