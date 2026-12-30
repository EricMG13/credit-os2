import { useCallback, useState, type SubmitEvent } from "react";
import { Button as AriaButton, Dialog, DialogTrigger, Popover } from "react-aria-components";
import { readAccount } from "../account";
import { Alert } from "@/components/alert/Alert";
import { action, CheckField, DeleteControl, viewBadge } from "./CollectionParts";
import { filterAst, withoutField } from "./FilterDrawer";
import {
  DEFAULT_SELECTION,
  reconcileWatchlists,
  selectionFromSavedView,
  selectorKey,
  type Selection,
} from "./ScopeBar";
import {
  availableColumnsForMode,
  packColumns,
  sameSort,
  SCREENER_PACKS,
  type ScreenerMode,
} from "./screenerPacks";
import { FOCUS } from "./ScreenerControls";
import { useResource } from "../useResource";
import {
  CoverageHttpError,
  deleteView,
  listViewsCollection,
  saveView,
  useSaveCapability,
  type CopySource,
  type SaveRevision,
} from "./workbenchApi";
import { useCollectionTask, WatchlistManager } from "./WatchlistManager";
import type { MetaPayload, SavedViewV2, SavedViewWritePayload, SortSpec } from "./workbenchTypes";
const POP =
  "right-0 z-40 w-96 max-w-[calc(100vw-2rem)] rounded-ds-md border border-border-hairline bg-surface-card p-3 text-text-primary shadow-2";
const TARGET = `min-h-8 min-w-8 rounded-ds-xs px-2 text-small font-medium ${FOCUS}`;
const NAME_INPUT = {
  name: "name",
  maxLength: 80,
  placeholder: "Saved view name",
  className: `min-h-8 w-full rounded-ds-sm border border-border-control bg-surface-card px-2.5 py-1.5 text-small text-text-primary placeholder:text-text-small-strong ${FOCUS}`,
  required: true,
};
type SavedView = SavedViewV2 & SaveRevision;
type Snapshot = Omit<SavedViewWritePayload, "name" | "shared" | "deskDefault"> & CopySource;
type SourceSync =
  | { kind: "saved"; view: SavedView }
  | { kind: "deleted"; id: string }
  | { kind: "reloaded"; views: SavedView[] | null };
type MenuProps = {
  snapshot: Snapshot;
  onApplyView: (v: SavedView) => void;
  onSyncSource: (action: SourceSync) => void;
};
function SavedViewsMenu(p: MenuProps) {
  const { error, value } = useResource(listViewsCollection);
  if (error) return <p role="alert">Saved views could not be loaded.</p>;
  return (
    value && <ViewEditor {...p} initial={value.views} initialSaveAuthority={value.saveAuthority} />
  );
}
function ViewEditor({
  initial,
  initialSaveAuthority,
  snapshot,
  onApplyView,
  onSyncSource,
}: MenuProps & { initial: SavedView[]; initialSaveAuthority: boolean }) {
  const [items, setItems] = useState<SavedView[] | null>(initial);
  const [saveAuthority, setSaveAuthority] = useState(initialSaveAuthority);
  const { value: account } = useResource(readAccount);
  const [target, setTarget] = useState<SavedView>();
  const capability = useSaveCapability("screens");
  const [confirming, setConfirming] = useState<string>();
  const { busy, issue, setIssue, run } = useCollectionTask("Saved views request failed.");
  const canDesk = account?.profile_type === "admin";
  if (!items) return null;
  const conflict = issue instanceof CoverageHttpError && issue.status === 409;
  const edit = (v?: SavedView) => {
    setTarget(v);
    setIssue(undefined);
  };
  const write = (body: SavedViewWritePayload, current?: SavedView, done?: () => void) =>
    void run(async () => {
      const op = !current && saveAuthority ? await capability.get() : undefined;
      const saved = await saveView(body, current, op, saveAuthority);
      if (!current && saveAuthority) capability.clear();
      setItems(current ? items.map((v) => (v.id === saved.id ? saved : v)) : [...items, saved]);
      if (current) onSyncSource({ kind: "saved", view: saved });
      done?.();
    });
  const remove = (id: string) => {
    setConfirming(undefined);
    void run(async () => {
      await deleteView(id);
      setItems(items.filter((item) => item.id !== id));
      onSyncSource({ kind: "deleted", id });
      if (target?.id === id) edit();
    });
  };
  const reload = () =>
    void run(async () => {
      const collection = await listViewsCollection();
      const views = collection?.views ?? null;
      capability.clear();
      setSaveAuthority(collection?.saveAuthority ?? false);
      setItems(views);
      onSyncSource({ kind: "reloaded", views });
      edit(views?.find((v) => v.id === target?.id));
    });
  const save = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const name = data.get("name");
    if (typeof name !== "string" || !name.trim()) return;
    const shared = data.has("shared") || data.has("deskDefault");
    const deskDefault = shared && (canDesk ? data.has("deskDefault") : !!target?.deskDefault);
    const notify = {
      levels: [],
      news: false,
      ...target?.notify,
      membership: data.has("membership"),
    };
    const body = { ...(target ?? snapshot), name: name.trim(), shared, deskDefault, notify };
    write(body, target, () => {
      form.reset();
      edit();
    });
  };
  const key = target ? [target.id, target.revision, target.revisionToken ?? ""].join(":") : "new";
  const title = conflict ? "This view changed elsewhere." : (issue?.message ?? "");
  const reloadAction = conflict && action("Reload latest", busy, reload);
  return (
    <DialogTrigger
      onOpenChange={(open) => {
        if (open && !target && saveAuthority) void capability.get();
        if (!open) setConfirming(undefined);
      }}
    >
      <AriaButton className={`${TARGET} border border-border-hairline bg-surface-card`}>
        Saved views ({items.length})
      </AriaButton>
      <Popover placement="bottom end" className={POP}>
        <Dialog aria-label="Saved views" className="grid gap-3 outline-none">
          {issue && (
            <Alert tone={conflict ? "warning" : "error"} title={title} action={reloadAction} />
          )}
          {items.length ? (
            <ul className="max-h-56 divide-y divide-border-hairline overflow-y-auto rounded-ds-sm border border-border-hairline">
              {items.map((v) => {
                const own = account?.id === v.owner;
                const { id, name, notify, deskDefault, shared } = v;
                const label = deskDefault ? "Clear default" : "Set default";
                const alerts = own && (notify?.membership || notify?.news || notify?.levels.length);
                const toggle = write.bind(null, { ...v, deskDefault: !deskDefault }, v, undefined);
                return (
                  <li key={id} className="grid gap-1 p-2">
                    <div className="flex flex-wrap items-center gap-1">
                      <AriaButton
                        slot="close"
                        className={`${TARGET} wrap-anywhere`}
                        onPress={onApplyView.bind(null, v)}
                      >
                        {name}
                      </AriaButton>
                      {deskDefault
                        ? viewBadge("Desk default", "brand")
                        : shared && viewBadge("Shared", "gray")}
                      {!!alerts && viewBadge("Alerts on", "sky")}
                      {!own && canDesk && shared && action(label, busy, toggle)}
                    </div>
                    {own && (
                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-hairline pt-1">
                        {action("Edit", busy, edit.bind(null, v))}
                        <DeleteControl
                          name={name}
                          color="link-destructive"
                          className="min-h-8 min-w-8 px-2"
                          busy={busy}
                          confirming={confirming === id}
                          onAsk={setConfirming.bind(null, id)}
                          onCancel={setConfirming.bind(null, undefined)}
                          onConfirm={remove.bind(null, id)}
                        />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-small">No saved views yet.</p>
          )}
          <form
            key={key}
            className="grid gap-2 border-t border-border-hairline pt-2"
            onSubmit={save}
          >
            <input {...NAME_INPUT} aria-label="Saved view name" defaultValue={target?.name} />
            <div className="flex flex-wrap gap-3 text-small">
              {CheckField("Shared", { name: "shared", defaultChecked: target?.shared })}
              {canDesk &&
                CheckField("Desk default", {
                  name: "deskDefault",
                  defaultChecked: target?.deskDefault,
                })}
              {CheckField("Notify when an issuer enters or leaves this view", {
                name: "membership",
                defaultChecked: target?.notify?.membership,
              })}
            </div>
            <div className="flex justify-end gap-2">
              {target && action("Cancel edit", busy, edit.bind(null, undefined))}
              {action(target ? "Save changes" : "Save view", busy)}
            </div>
          </form>
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}
const DEFAULT_SORT: SortSpec[] = [{ field: "issuer.name", dir: "asc" }];
function savedPeriod(period: Selection["period"]["selector"]): Snapshot["period"] {
  if (period.kind === "group") return { mode: "group", groupId: period.key };
  if (period.kind === "range") return { mode: "range", start: period.start, end: period.end };
  return { mode: "latest" };
}
export function useSavedViewState(
  initialMeta: MetaPayload,
  linkedIssuer?: string,
  disabled = false,
  search?: URLSearchParams,
  initialView?: SavedView,
) {
  const [watchlists, setWatchlists] = useState<MetaPayload["watchlists"]>();
  const meta = disabled || !watchlists ? initialMeta : { ...initialMeta, watchlists };
  const [selection, setSelection] = useState<Selection>(() => {
    if (initialView) return selectionFromSavedView(initialView, initialMeta);
    const watchlist = disabled
      ? undefined
      : initialMeta.watchlists.find(({ id }) => id === search?.get("watchlist"));
    return {
      ...DEFAULT_SELECTION,
      scope: watchlist
        ? {
            label: `Watchlist · ${watchlist.name}`,
            selector: { kind: "watchlist", watchlistId: watchlist.id },
          }
        : DEFAULT_SELECTION.scope,
      filters: linkedIssuer
        ? { completeness: "and", leaves: [{ op: "eq", field: "issuer.key", value: linkedIssuer }] }
        : DEFAULT_SELECTION.filters,
    };
  });
  const onWatchlists = useCallback((items: MetaPayload["watchlists"]) => {
    setWatchlists(items);
    setSelection((current) => reconcileWatchlists(current, items));
  }, []);
  const pack = SCREENER_PACKS.find(({ id }) => id === search?.get("pack"));
  const metric = availableColumnsForMode("issuers").find(({ id }) => id === search?.get("metric"));
  const [source, setSource] = useState(initialView);
  const [held, setHeld] = useState<Partial<Snapshot> & { seq?: number; mode?: ScreenerMode }>(
    () => {
      if (initialView)
        return {
          ...initialView,
          mode: initialView.subView === "instruments" ? "instruments" : "issuers",
        };
      return pack || metric || search?.get("lens") === "screener"
        ? {
            lens: "screener",
            subView: "issuers",
            columns: metric ? ["issuer.name", metric.id] : undefined,
          }
        : {};
    },
  );
  const initialPack = initialView || held.seq !== undefined ? undefined : pack?.id;
  const lens = held.lens ?? "monitor";
  const sort = held.sort ?? DEFAULT_SORT;
  const screenerMode = held.mode ?? "issuers";
  const setLens = (next: SavedViewV2["lens"]) => {
    if (next === lens) return;
    const subView = next === "screener" ? screenerMode : "overview";
    const order = next === "monitor" ? DEFAULT_SORT : sort;
    setHeld({ ...held, lens: next, subView, trend: undefined, sort: order });
  };
  const syncSource = useCallback((sync: SourceSync) => {
    setSource((current) => {
      if (!current) return current;
      if (sync.kind === "saved") return current.id === sync.view.id ? sync.view : current;
      if (sync.kind === "deleted") return current.id === sync.id ? undefined : current;
      return sync.views?.find((view) => view.id === current.id);
    });
  }, []);
  const apply = (saved: SavedView) => {
    setSource(saved);
    const mode = saved.subView === "instruments" ? saved.subView : "issuers";
    setHeld((current) => ({ ...saved, seq: (current.seq ?? 0) + 1, mode }));
    setSelection(selectionFromSavedView(saved, meta));
  };
  const scope = selection.scope.selector;
  const period = selection.period.selector;
  const reference = selection.reference.selector;
  const snapshot: Snapshot = {
    copiedFromId: source?.id,
    copiedFromRevisionToken: source?.revisionToken,
    trend: held.trend,
    schemaVersion: 2,
    lens,
    sort,
    instrumentMatchMode: held.instrumentMatchMode ?? "same_tranche",
    subView: held.subView ?? "overview",
    scope: scope.kind === "sector" ? { kind: "sector", sector: scope.values[0] ?? "" } : scope,
    recommendationReference: reference,
    period: savedPeriod(period),
    filter: filterAst(selection.filters) ?? { op: "and", children: [] },
    columns:
      held.columns ?? packColumns(initialPack ?? "credit_overview", screenerMode).map((c) => c.id),
  };
  const fingerprint = JSON.stringify(snapshot);
  const [baseline, setBaseline] = useState({ source, fingerprint });
  if (baseline.source !== source) setBaseline({ source, fingerprint });
  const activeScreen = source?.revisionToken
    ? { id: source.id, revision: source.revisionToken }
    : undefined;
  const dirty = baseline.source === source && baseline.fingerprint !== fingerprint;
  const unsupported =
    (period.kind === "range" || snapshot.instrumentMatchMode === "any_tranche") &&
    "This saved period or tranche match is unavailable here.";
  const revisions = [scope, reference].map((selector) =>
    selector.kind === "watchlist"
      ? meta.watchlists.find((item) => item.id === selector.watchlistId)?.revision
      : undefined,
  );
  return {
    activeScreen,
    dirty,
    revisions,
    selection,
    setSelection,
    lens,
    setLens,
    screenerMode,
    seq: held.seq,
    screener: {
      initialPack,
      columns: held.columns?.length ? held.columns : null,
      sort,
      onModeChange: (mode: ScreenerMode) => {
        setHeld((v) => ({ ...v, subView: mode, mode }));
      },
      onViewStateChange: (columns: string[], nextSort: SortSpec[]) => {
        setHeld((current) => {
          const prevSort = current.sort ?? DEFAULT_SORT;
          const sort = sameSort(prevSort, nextSort) ? prevSort : nextSort;
          const sameColumns =
            current.columns !== undefined &&
            current.columns.length === columns.length &&
            current.columns.every((col, i) => col === columns[i]);
          if (sameColumns && sort === current.sort) return current;
          return { ...current, columns, sort };
        });
      },
    },
    scopeBar: {
      meta,
      selection,
      lens,
      onLensChange: setLens,
      onChange: (next: Selection) => {
        if (selectorKey(next.reference.selector) === selectorKey(reference)) setSelection(next);
        else setSelection({ ...next, filters: withoutField(next.filters, "heatmap") });
      },
      toolbarExtra: !disabled && (
        <>
          <SavedViewsMenu snapshot={snapshot} onApplyView={apply} onSyncSource={syncSource} />
          <WatchlistManager onWatchlists={onWatchlists} displayedView={snapshot} />
        </>
      ),
    },
    unsupported,
  };
}
