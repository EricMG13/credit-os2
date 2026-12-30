import { useCallback, useEffect, useId, useState, type ChangeEvent } from "react";
import { Button as AriaButton, Dialog, DialogTrigger, Popover } from "react-aria-components";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { readAccount } from "../account";
import { useResource } from "../useResource";
import { action, CheckField, DeleteControl, rowAction, viewBadge } from "./CollectionParts";
import { FOCUS } from "./ScreenerControls";
import {
  CoverageHttpError,
  useSaveCapability,
  watchlistBody,
  watchlistsApi,
  type SaveWatchlist,
} from "./workbenchApi";
import type { Watchlist } from "./workbenchTypes";

const INPUT = `min-h-8 w-full rounded-ds-sm border border-border-control bg-surface-card px-2.5 py-1.5 text-small text-text-primary placeholder:text-text-small-strong ${FOCUS}`;
const TARGET = `min-h-8 min-w-8 rounded-ds-xs px-2 text-small font-medium ${FOCUS}`;
const EMPTY = {
  name: "",
  kind: "issuers" as Watchlist["kind"],
  text: "",
  shared: false,
  desk: false,
};
const SIZE_ERROR = "Watchlist request exceeds the 65,536-byte limit. Remove some items and retry.";
const tooLarge = (body: string) => new TextEncoder().encode(body).length > 65_536;

export function WatchlistManager({
  onWatchlists,
  displayedView,
}: {
  onWatchlists: (items: Watchlist[]) => void;
  displayedView?: object;
}) {
  const itemsId = useId();
  const { value, error } = useResource(watchlistsApi.listCollection);
  const [updated, setUpdated] = useState<SaveWatchlist[] | null>();
  const [reloadedAuthority, setReloadedAuthority] = useState<boolean>();
  const items = updated === undefined ? (value === null ? null : value?.items) : updated;
  const saveAuthority = reloadedAuthority ?? value?.saveAuthority ?? false;
  useEffect(() => {
    if (items !== undefined) onWatchlists(items ?? []);
  }, [items, onWatchlists]);
  const ready = items != null;
  const loadAccount = useCallback(
    (signal: AbortSignal) => (ready ? readAccount(signal) : Promise.resolve(null)),
    [ready],
  );
  const { value: account, error: accountError } = useResource(loadAccount);
  const [target, setTarget] = useState<SaveWatchlist>();
  const [source, setSource] = useState<SaveWatchlist>();
  const capability = useSaveCapability("watchlists");
  const [confirming, setConfirming] = useState<string>();
  const [draft, setDraft] = useState(EMPTY);
  const { busy, issue, setIssue, run } = useCollectionTask("Watchlist request failed.");
  const keys = draft.text
    .split(/\r?\n/)
    .map((part) => part.trim())
    .filter(Boolean);
  const parsed = [...new Set(keys)];
  const change = (patch: Partial<typeof EMPTY>) => {
    setDraft((current) => ({ ...current, ...patch }));
  };
  const input = (key: "name" | "text" | "kind") => ({
    className: INPUT,
    value: draft[key],
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
      change({ [key]: event.target.value });
    },
  });
  if (!items) return error ? <p role="alert">Watchlists could not be loaded.</p> : null;

  const canDesk = account?.profile_type === "admin";
  const { kind, shared, desk } = draft;
  const name = draft.name.trim();
  const own = (item: Watchlist) => account?.id === item.ownerId;
  const fields = { name, kind, items: parsed, shared };
  const baseFields = canDesk ? { ...fields, deskDefault: desk } : fields;
  const body = saveAuthority
    ? watchlistBody(
        {
          ...baseFields,
          copiedFromId: source?.id,
          copiedFromRevisionToken: source?.revisionToken,
        },
        target?.revisionToken,
        displayedView,
      )
    : watchlistBody(baseFields, target?.revision);
  const itemError =
    parsed.length > 2000
      ? "Watchlists hold at most 2,000 items."
      : parsed.some((item) => Array.from(item).length > 120)
        ? "Each item must be at most 120 characters."
        : tooLarge(body)
          ? SIZE_ERROR
          : null;
  const conflict = issue instanceof CoverageHttpError && issue.status === 409;
  const edit = (item?: SaveWatchlist, copy = false) => {
    setTarget(copy ? undefined : item);
    setSource(copy ? item : undefined);
    setIssue(undefined);
    if (item) {
      const { name, kind, items, shared, deskDefault: desk } = item;
      const flags = copy ? { shared: false, desk: false } : { shared, desk };
      setDraft({ name, kind, text: items.join("\n"), ...flags });
    } else setDraft(EMPTY);
    if (copy && saveAuthority) {
      capability.clear();
      void capability.get();
    }
  };
  const cancel = edit.bind(null, undefined, false);
  const write = (request: string, current?: Watchlist, done?: () => void) =>
    void run(async () => {
      if (tooLarge(request)) {
        setIssue(new Error(SIZE_ERROR));
        return;
      }
      const op = !current && saveAuthority ? await capability.get() : undefined;
      const saved = await watchlistsApi.save(request, current?.id, op);
      if (!current && saveAuthority) capability.clear();
      setUpdated(
        current ? items.map((item) => (item.id === saved.id ? saved : item)) : [...items, saved],
      );
      done?.();
    });
  const remove = (id: string) => {
    setConfirming(undefined);
    void run(async () => {
      await watchlistsApi.remove(id);
      setUpdated(items.filter((item) => item.id !== id));
      if (target?.id === id) edit();
    });
  };
  const reload = () =>
    void run(async () => {
      const collection = await watchlistsApi.listCollection();
      capability.clear();
      setReloadedAuthority(collection?.saveAuthority ?? false);
      setUpdated(collection ? collection.items : null);
      edit(collection?.items.find((item) => item.id === target?.id));
    });

  const toggleDesk = (item: SaveWatchlist) => {
    const { name, kind, items, shared, deskDefault, revision, revisionToken } = item;
    const request = watchlistBody(
      { name, kind, items, shared, deskDefault: !deskDefault },
      saveAuthority ? revisionToken : revision,
    );
    write(request, item);
  };

  return (
    <DialogTrigger
      onOpenChange={(open) => {
        if (open && !target && saveAuthority) void capability.get();
        if (!open) setConfirming(undefined);
      }}
    >
      <AriaButton className={`${TARGET} border border-border-hairline bg-surface-card`}>
        Watchlists ({items.length})
      </AriaButton>
      <Popover
        placement="bottom end"
        className="z-40 w-96 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-ds-md border border-border-hairline bg-surface-card p-3 text-text-primary shadow-2"
      >
        <Dialog aria-label="Watchlists" className="grid gap-3 outline-none">
          {accountError && <p role="alert">{accountError}</p>}
          {issue && (
            <Alert
              tone={conflict ? "warning" : "error"}
              title={conflict ? "This watchlist changed elsewhere." : issue.message}
              action={conflict && action("Reload latest", busy, reload)}
            />
          )}
          {items.length ? (
            <ul className="max-h-56 divide-y divide-border-hairline overflow-y-auto rounded-ds-sm border border-border-hairline">
              {items.map((item) => {
                const { id, name, kind, shared, deskDefault } = item;
                const owner = own(item);
                return (
                  <li key={id} className="flex flex-wrap items-center gap-1 p-2">
                    <span className="min-w-0 text-small font-medium wrap-anywhere">{name}</span>
                    {deskDefault
                      ? viewBadge("Desk default", "brand")
                      : shared && viewBadge("Shared", "gray")}
                    {viewBadge(`${String(item.items.length)} ${kind}`, "gray")}
                    {owner && rowAction("Edit", busy, edit.bind(null, item, false))}
                    {saveAuthority &&
                      item.revisionToken &&
                      rowAction("Copy", busy, edit.bind(null, item, true))}
                    {owner && (
                      <DeleteControl
                        name={name}
                        color="link-gray"
                        className="min-h-8 min-w-8"
                        busy={busy}
                        confirming={confirming === id}
                        onAsk={setConfirming.bind(null, id)}
                        onCancel={setConfirming.bind(null, undefined)}
                        onConfirm={remove.bind(null, id)}
                      />
                    )}
                    {!owner &&
                      canDesk &&
                      shared &&
                      rowAction(
                        deskDefault ? "Clear default" : "Set default",
                        busy,
                        toggleDesk.bind(null, item),
                      )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-small">No watchlists yet.</p>
          )}
          <form
            className="grid gap-2 border-t border-border-hairline pt-2"
            onSubmit={(event) => {
              event.preventDefault();
              if (name && !itemError && (!target || own(target))) write(body, target, cancel);
            }}
          >
            <input
              aria-label="Watchlist name"
              placeholder="Watchlist name"
              maxLength={80}
              {...input("name")}
            />
            <select aria-label="Watchlist kind" {...input("kind")}>
              <option value="issuers">Issuers</option>
              <option value="instruments">Instruments</option>
            </select>
            <div className="grid gap-1.5">
              <label htmlFor={itemsId} className="text-small font-medium">
                Watchlist items
              </label>
              <p id={`${itemsId}-hint`} className="text-caption text-text-small-strong">
                {kind === "issuers"
                  ? "Enter issuer keys, one per line."
                  : "Enter tranche keys, FIGIs or Bloomberg identifiers, one per line. An issuer key includes all its tranches."}
              </p>
              <textarea
                id={itemsId}
                aria-invalid={itemError ? true : undefined}
                aria-describedby={`${itemsId}-hint${itemError ? ` ${itemsId}-error` : ""}`}
                rows={3}
                {...input("text")}
              />
            </div>
            {itemError && (
              <p id={`${itemsId}-error`} role="alert" className="text-error-text">
                {itemError}
              </p>
            )}
            <div className="flex flex-wrap gap-3 text-small">
              {CheckField("Shared", {
                checked: shared,
                onChange: change.bind(null, { shared: !shared, desk: !shared && desk }),
              })}
              {canDesk &&
                CheckField("Desk default", {
                  checked: desk,
                  onChange: change.bind(null, { desk: !desk, shared: !desk || shared }),
                })}
            </div>
            <div className="flex justify-end gap-2">
              {(target || source) && action(target ? "Cancel edit" : "Cancel copy", busy, cancel)}
              <Button
                type="submit"
                size="sm"
                className="min-h-8"
                isDisabled={busy || !name || Boolean(itemError)}
              >
                {target ? "Save changes" : "Create watchlist"}
              </Button>
            </div>
          </form>
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}

/** Shared busy/error/runner state for saved views and watchlist collection editors. */
export function useCollectionTask(fallbackMessage: string) {
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState<Error>();
  const run = async (task: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setIssue(undefined);
    try {
      await task();
    } catch (error) {
      setIssue(error instanceof CoverageHttpError ? error : new Error(fallbackMessage));
    } finally {
      setBusy(false);
    }
  };
  return { busy, issue, setIssue, run };
}
