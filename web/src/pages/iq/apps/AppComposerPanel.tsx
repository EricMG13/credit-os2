import { useCallback, useEffect, useMemo, useRef, useState, useTransition } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { RequestError } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { AppBlock, AppDefinition, AppPreview, PreviewAppRequest, SavedApp } from "./appsApi";
import { AppSharingPanel, RECHECK_INCONCLUSIVE } from "./AppSharingPanel";
import type { SourceRecheck } from "./AppSharingPanel";
import { AppTemplatesPanel, TemplateHolds } from "./AppTemplatesPanel";
import { TrialGridPanel } from "./TrialGridPanel";

const DRAFT: AppDefinition = {
  schemaVersion: 1,
  title: "",
  purpose: "Review approved observations.",
  subjectType: "cohort",
  audienceRequest: "private",
  defaultCutoffPolicy: "as_of_date",
  outputType: "metric_summary",
  updatePolicy: "manual",
  inputs: [],
  blocks: [],
  suggestedText: "",
  essentialDisclosures: {
    preserveWarnings: true,
    preserveExclusions: true,
    preserveLimitations: true,
  },
};
const BLOCK_LIMIT = 12;
const SAFE_TRIAL_DEFINITION: AppDefinition = {
  ...DRAFT,
  title: "Generic Trial-3",
  purpose: "Check clauses in sample documents.",
  subjectType: "instrument",
  outputType: "evidence_brief",
  blocks: [
    {
      blockId: "clause_check",
      kind: "evidence_link",
      order: 0,
      inputBindings: [],
      display: { density: "compact", showWarnings: true },
      optional: false,
      capabilityPin: null,
      methodRef: null,
      pauseRule: null,
    },
  ],
};
const VIEWS = ["Composer", "Templates", "Trial-3 Grid", "Sharing & Versions"] as const;
const TRIAL_NOTE = "border-t border-border-hairline bg-surface-subtle p-3 text-small";
const RELOAD_FAILURE =
  "Rolled back app, but failed to reload its live state. Reopen it from Saved apps.";
const PREVIEW_RELOADED =
  "This app was updated in another session; reloaded the latest version before previewing.";
const PREVIEW_RELOAD_FAILURE =
  "This app changed in another session, but reloading it failed. Reopen it from Saved apps and try again.";
const GRANT_UPDATED = "Your access to this app changed; reloaded the current authorized version.";
const APP_UNAVAILABLE = "This app is no longer available under your current access.";
const LIVE_LABELS = {
  obsolete_capability_schema: "Obsolete capability schema",
  unverified_migration_required: "Unverified migration required",
  capability_unavailable: "Unavailable under current access",
};

export function AppComposerPanel({ viewerId }: { viewerId?: number }) {
  return <ComposerSession key={String(viewerId ?? "")} />;
}

function ComposerSession() {
  const [denied, setDenied] = useState("");
  const onAccessError = useCallback((failure: unknown) => {
    if (api.appPermissionDenied(failure)) setDenied(api.appFailureMessage(failure, ""));
  }, []);
  if (denied)
    return (
      <div className="p-3 text-small">
        <p role="alert">{denied}</p>
        <Action
          label="Retry app access"
          onPress={() => {
            setDenied("");
          }}
        />
      </div>
    );
  return <Composer onAccessError={onAccessError} />;
}

type Writer = "composer" | "sharing" | "templates";
type WriteTask = "create" | "save" | "attach";
type PendingWrite = { task: WriteTask; signature: string; appId: string; operationId: string };
type PendingReload = {
  appId: string;
  accessRole: "owner" | "shared" | "desk_default";
  version: number;
  grantedVersion?: number;
  rev: number;
  seq: number;
};
function Composer({ onAccessError }: { onAccessError: (failure: unknown) => void }) {
  const locks = useRef({ owners: new Set<Writer>(), pendingFocus: false });
  const activeTask = useRef<AbortController>(null);
  const pendingWrite = useRef<PendingWrite>(null);
  const listSeq = useRef(0);
  const catalogue = useResource(api.getAppCatalogue, { onError: onAccessError });
  const loadApps = useCallback(async (signal: AbortSignal) => {
    const gen = ++listSeq.current;
    const result = await api.listApps(signal);
    return { ...result, gen };
  }, []);
  const listing = useResource(loadApps, { onError: onAccessError });
  const refreshCatalogue = catalogue.retry;
  const refreshApps = listing.retry;
  const form = useRef<HTMLFormElement>(null);
  const [draftKey, setDraftKey] = useState(0);
  const [saved, setSaved] = useState<SavedApp>();
  const [createdApps, setCreatedApps] = useState<Record<string, string>>({});
  const [titleOverrides, setTitleOverrides] = useState(
    () => new Map<string, { title: string; clearAtGen: number }>(),
  );
  const [listSnapshot, setListSnapshot] = useState(listing.value);
  const [accessCheckGen, setAccessCheckGen] = useState<number | null>(null);
  const [pendingReload, setPendingReload] = useState<PendingReload>();
  const [unavailable, setUnavailable] = useState<{ ids: Set<string>; clearAtGen: number }>(() => ({
    ids: new Set<string>(),
    clearAtGen: 0,
  }));
  const [refreshTick, setRefreshTick] = useState(0);
  const [title, setTitle] = useState(DRAFT.title);
  const [blocks, setBlocks] = useState(DRAFT.blocks);
  const [view, setView] = useState<(typeof VIEWS)[number]>("Composer");
  const [sharingOpened, setSharingOpened] = useState(false);
  const [templatesOpened, setTemplatesOpened] = useState(false);
  const [loadTemplates, setLoadTemplates] = useState(() => api.listAppTemplates);
  const [safeAlternativeLabel, setSafeAlternativeLabel] = useState("");
  const [templateHolds, setTemplateHolds] = useState(() => new Map<string, string[]>());
  const [restricted, setRestricted] = useState(false);
  const [preview, setPreview] = useState<AppPreview>();
  const [mutating, setMutating] = useState(false);
  const [busy, startTransition] = useTransition();
  const [message, setMessage] = useState<{ text: string; error?: true }>();
  const refreshAndCheckApps = useCallback(() => {
    setAccessCheckGen(listSeq.current + 1);
    refreshApps();
  }, [refreshApps]);
  const refreshResources = useCallback(() => {
    setPreview(undefined);
    refreshCatalogue();
    refreshAndCheckApps();
    setLoadTemplates(() => api.listAppTemplates.bind(null));
    setRefreshTick((tick) => tick + 1);
  }, [refreshCatalogue, refreshAndCheckApps]);
  useEffect(() => {
    const revalidate = (event: Event) => {
      if (event.type !== "focus" && document.visibilityState !== "visible") return;
      if (locks.current.owners.size) locks.current.pendingFocus = true;
      else refreshResources();
    };
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", revalidate);
    return () => {
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", revalidate);
    };
  }, [refreshResources]);
  const setLock = useCallback(
    (writer: Writer, held: boolean) => {
      const active = locks.current;
      if (held) active.owners.add(writer);
      else if (!active.owners.delete(writer)) return;
      setMutating(active.owners.size > 0);
      if (!active.owners.size && active.pendingFocus) {
        active.pendingFocus = false;
        refreshResources();
      }
    },
    [refreshResources],
  );
  const onSharingBusy = useCallback(
    (busy: boolean) => {
      setLock("sharing", busy);
    },
    [setLock],
  );
  const onTemplatesBusy = useCallback(
    (busy: boolean) => {
      setLock("templates", busy);
    },
    [setLock],
  );

  const base = saved?.definition ?? DRAFT;
  const definition = useMemo(() => ({ ...base, title, blocks }), [base, title, blocks]);
  const clear = () => {
    setPreview(undefined);
  };
  const reset = useCallback((app?: SavedApp, keepBindings = false) => {
    setSaved(app);
    setTitle(app?.definition.title ?? DRAFT.title);
    setBlocks(app?.definition.blocks ?? DRAFT.blocks);
    if (!keepBindings) {
      setDraftKey((key) => key + 1);
      setRestricted(false);
    }
    setMessage(undefined);
    setPreview(undefined);
  }, []);
  const showSaved = useCallback(
    (app: SavedApp, keepBindings = false) => {
      pendingWrite.current = null;
      const ordered = [...app.definition.blocks].sort((a, b) => a.order - b.order);
      reset({ ...app, definition: { ...app.definition, blocks: ordered } }, keepBindings);
    },
    [reset],
  );
  const markUnavailable = useCallback(
    (revokedId: string) => {
      const clearAtGen = listSeq.current + 1;
      setUnavailable(({ ids }) => ({ ids: new Set(ids).add(revokedId), clearAtGen }));
      setCreatedApps((created) =>
        Object.fromEntries(Object.entries(created).filter(([appId]) => appId !== revokedId)),
      );
      refreshAndCheckApps();
      setMessage({ error: true, text: APP_UNAVAILABLE });
    },
    [refreshAndCheckApps],
  );
  const invalidateSaved = useCallback(
    (revokedId: string) => {
      activeTask.current?.abort();
      pendingWrite.current = null;
      setPendingReload(undefined);
      reset();
      markUnavailable(revokedId);
    },
    [reset, markUnavailable],
  );
  useEffect(() => {
    if (!pendingReload) return;
    const { appId } = pendingReload;
    const controller = new AbortController();
    const { signal } = controller;
    void api.getApp(appId, signal).then(
      (app) => {
        if (signal.aborted) return;
        showSaved(app);
        setPendingReload(undefined);
      },
      (failure: unknown) => {
        if (signal.aborted) return;
        if (api.appUnavailableMask(failure)) invalidateSaved(appId);
        else {
          setPendingReload(undefined);
          onAccessError(failure);
          setMessage({ error: true, text: api.appFailureMessage(failure, APP_UNAVAILABLE) });
        }
      },
    );
    return () => {
      controller.abort();
    };
  }, [pendingReload, showSaved, invalidateSaved, onAccessError]);
  if (!busy && listing.value && listSnapshot !== listing.value) {
    setListSnapshot(listing.value);
    setCreatedApps({});
    const { gen } = listing.value;
    const pendingTitles = [...titleOverrides].filter(([, { clearAtGen }]) => gen < clearAtGen);
    if (pendingTitles.length !== titleOverrides.size) setTitleOverrides(new Map(pendingTitles));
    if (unavailable.ids.size && gen >= unavailable.clearAtGen) {
      setUnavailable({ ids: new Set<string>(), clearAtGen: 0 });
    }
    if (accessCheckGen !== null && gen >= accessCheckGen) {
      setAccessCheckGen(null);
      const target = saved ?? pendingReload;
      if (target) {
        const listed = listing.value.apps.find((app) => app.appId === target.appId);
        const role = target.accessRole ?? "owner";
        if (!listed || (listed.accessRole ?? "owner") !== role) {
          setPendingReload(undefined);
          reset();
          setMessage({ error: true, text: APP_UNAVAILABLE });
        } else if (
          role !== "owner" &&
          ((listed.grantedVersion ?? listed.version) !==
            (target.grantedVersion ?? target.version) ||
            listed.rev !== target.rev)
        ) {
          reset();
          setPendingReload({
            appId: target.appId,
            accessRole: role,
            version: listed.version,
            grantedVersion: listed.grantedVersion,
            rev: listed.rev,
            seq: (pendingReload?.seq ?? 0) + 1,
          });
        }
      }
    }
  }
  const listingAlert = listing.error && (
    <div className="flex flex-wrap items-center gap-2">
      <p role="alert">Saved apps could not be refreshed.</p>
      <Action label="Retry saved apps" onPress={refreshAndCheckApps} />
    </div>
  );
  if (!catalogue.value || !listing.value)
    return (
      <>
        {listingAlert}
        {catalogue.error && (
          <p role="alert">Apps could not be loaded. Refocus this window to retry.</p>
        )}
        {!catalogue.error && !listing.error && <p role="status">Loading apps…</p>}
      </>
    );
  const id = saved?.appId;
  const heldClauses =
    definition.subjectType === "instrument" &&
    definition.outputType === "evidence_brief" &&
    definition.blocks.some((block) => block.methodRef?.methodId === "frame-question")
      ? ["K3_REAL_DEAL_FIELDS", "K9A_EXECUTED_REPLACEMENT"]
      : (templateHolds.get(id ?? "") ?? []);
  const { apps } = listing.value;
  const archived =
    saved?.status === "archived" ||
    apps.some((app) => app.appId === id && app.status === "archived");
  const readOnly =
    archived || saved?.accessRole === "shared" || saved?.accessRole === "desk_default";
  const disabled = { save: !blocks.length || readOnly, attach: !saved || readOnly };
  const saveLabel = saved ? "Save version" : "Save as app";
  const fields = catalogue.value.capabilities.flatMap((source) =>
    source.fields.map((field) => ({ source, field })),
  );
  const archivedIds = new Set(apps.filter((a) => a.status !== "private").map((a) => a.appId));
  if (id && archived) archivedIds.add(id);
  const canShowTitle = (appId: string) => !archivedIds.has(appId) && !unavailable.ids.has(appId);
  const appTitles = new Map<string, string>();
  for (const { appId, title } of apps) {
    if (canShowTitle(appId)) appTitles.set(appId, title);
  }
  for (const [appId, title] of Object.entries(createdApps)) {
    if (canShowTitle(appId)) appTitles.set(appId, title);
  }
  for (const [appId, { title }] of titleOverrides) {
    if (canShowTitle(appId)) appTitles.set(appId, title);
  }
  if (id && canShowTitle(id)) appTitles.set(id, base.title);
  const fieldOptions = fields.map(({ source, field }, i): Option => [
    String(i),
    `${source.connectorId} · ${field.label}`,
  ]);
  function blockLabel({ kind, capabilityPin: pin }: AppBlock) {
    if (restricted || !pin || "unavailable" in pin) return kind.replaceAll("_", " ");
    const match = fields.find(
      ({ source, field }) =>
        source.connectorId === pin.connectorId && field.fieldId === pin.fieldId,
    );
    return match?.field.label ?? kind.replaceAll("_", " ");
  }
  async function loadApp(id: string, signal?: AbortSignal, createFailure?: string) {
    const app = await api.getApp(id, signal).catch((error: unknown) => {
      if (signal?.aborted) throw error;
      if (api.appUnavailableMask(error)) {
        if (id === saved?.appId) invalidateSaved(id);
        else markUnavailable(id);
        return;
      }
      onAccessError(error);
      if (!signal) throw error;
      reset();
      setMessage({ error: true, text: createFailure ?? RELOAD_FAILURE });
      if (!createFailure) throw error;
    });
    if (!app || signal?.aborted) return;
    showSaved(app);
  }
  function clearUnavailable(appId: string) {
    setUnavailable((previous) => {
      if (!previous.ids.has(appId)) return previous;
      const ids = new Set(previous.ids);
      ids.delete(appId);
      return { ...previous, ids };
    });
  }
  async function openCreated(id: string, title: string, signal: AbortSignal, clauses: string[]) {
    setPendingReload(undefined);
    setAccessCheckGen(null);
    clearUnavailable(id);
    setCreatedApps((created) => ({ ...created, [id]: title }));
    if (clauses.length) setTemplateHolds((holds) => new Map(holds).set(id, clauses));
    if (!locks.current.pendingFocus) refreshApps();
    await loadApp(id, signal, "The app was created. Reopen it from Saved apps to load it.");
    if (!signal.aborted) setView("Composer");
  }
  function selectApp(id: string) {
    if (busy || pendingReload || locks.current.owners.size) return;
    pendingWrite.current = null;
    clear();
    if (!id) {
      reset();
      return;
    }
    startTransition(async () => {
      try {
        await loadApp(id);
      } catch (failure) {
        setMessage({
          text: api.appFailureMessage(failure, "The selected app is unavailable."),
          error: true,
        });
      }
    });
  }
  function invalidateDefinitionWrite() {
    if (pendingWrite.current?.task !== "attach") pendingWrite.current = null;
  }
  function move(index: number, to: number) {
    const ordered = [...blocks];
    const [block] = ordered.splice(index, 1);
    if (!block) return;
    ordered.splice(to, 0, block);
    invalidateDefinitionWrite();
    setBlocks(ordered.map((item, order) => ({ ...item, order })));
    clear();
  }
  function addField(id: string) {
    const entry = fields[Number(id)];
    if (!id || !entry || blocks.length >= BLOCK_LIMIT) return;
    const { connectorId, activeVersion: descriptorVersion } = entry.source;
    const { fieldId, schemaSha256 } = entry.field;
    const order = Math.max(-1, ...blocks.map((block) => block.order)) + 1;
    const block: AppBlock = {
      blockId: `metric-${crypto.randomUUID()}`,
      kind: "metric",
      order,
      capabilityPin: { connectorId, descriptorVersion, fieldId, schemaSha256 },
      inputBindings: [],
      display: { density: "compact", showWarnings: true },
      optional: false,
      methodRef: null,
      pauseRule: null,
    };
    invalidateDefinitionWrite();
    setBlocks([...blocks, block]);
    clear();
  }
  const edited = blocks !== base.blocks || title !== base.title;
  async function recheckSavedApp(current: SavedApp, signal: AbortSignal): Promise<SourceRecheck> {
    try {
      const fresh = await api.getApp(current.appId, signal);
      if (signal.aborted) return "handled";
      const oldRole = current.accessRole ?? "owner";
      const newRole = fresh.accessRole ?? "owner";
      if (
        newRole !== oldRole ||
        (newRole !== "owner" &&
          ((fresh.grantedVersion ?? fresh.version) !==
            (current.grantedVersion ?? current.version) ||
            fresh.rev !== current.rev))
      ) {
        showSaved(fresh);
        const clearAtGen = listSeq.current + 1;
        setTitleOverrides((previous) =>
          new Map(previous).set(fresh.appId, { title: fresh.definition.title, clearAtGen }),
        );
        refreshAndCheckApps();
        setMessage({ error: true, text: GRANT_UPDATED });
        return "handled";
      }
      return "valid";
    } catch (recheck) {
      if (signal.aborted) return "handled";
      if (api.appUnavailableMask(recheck)) {
        invalidateSaved(current.appId);
        return "handled";
      }
      if (api.appPermissionDenied(recheck)) {
        onAccessError(recheck);
        return "handled";
      }
      return "inconclusive";
    }
  }
  async function runPreview(bindings: PreviewAppRequest["bindings"], signal: AbortSignal) {
    const aborted = () => signal.aborted;
    const pinned = saved && !edited ? saved : undefined;
    const target = pinned
      ? { appId: pinned.appId, expectedVersion: pinned.version, expectedRev: pinned.rev }
      : { definition };
    let result: AppPreview | undefined;
    try {
      result = await api.previewApp({ ...target, bindings, simulateRestricted: restricted });
    } catch (failure) {
      if (
        !pinned ||
        !(failure instanceof RequestError) ||
        failure.status !== 409 ||
        failure.message !== "stale_revision"
      )
        throw failure;
    }
    if (aborted()) return;
    if (pinned && (!result || previewRevisionChanged(result, pinned))) {
      try {
        const app = await api.getApp(pinned.appId, signal);
        if (aborted()) return;
        showSaved(app, true);
      } catch (failure) {
        if (aborted()) return;
        if (api.appUnavailableMask(failure)) {
          invalidateSaved(pinned.appId);
          return;
        }
        if (api.appPermissionDenied(failure)) throw failure;
        setMessage({ error: true, text: PREVIEW_RELOAD_FAILURE });
        return;
      }
      setMessage({ error: true, text: PREVIEW_RELOADED });
    } else {
      setPreview(result);
    }
  }

  function writeIdentity(task: WriteTask, id: string, payload: unknown) {
    const signature = JSON.stringify([task, id, payload]);
    const pending = pendingWrite.current;
    if (pending?.signature === signature) return pending;
    const next = {
      task,
      signature,
      appId: id || `app-${crypto.randomUUID()}`,
      operationId: crypto.randomUUID(),
    };
    pendingWrite.current = next;
    return next;
  }

  async function save(appId: string, signal: AbortSignal) {
    const identity = writeIdentity(saved ? "save" : "create", appId, [saved?.rev, definition]);
    const body = { definition, operationId: identity.operationId };
    const receipt = saved
      ? await api.saveAppVersion(saved.appId, { ...body, expectedRev: saved.rev })
      : await api.createApp({ ...body, appId: identity.appId });
    if (signal.aborted) return;
    pendingWrite.current = null;
    setAccessCheckGen(null);
    clearUnavailable(receipt.appId);
    const hasUnavailable = blocks.some(
      (block) => block.capabilityPin && "unavailable" in block.capabilityPin,
    );
    setSaved({
      ...receipt,
      definition,
      liveStatus: hasUnavailable ? "capability_unavailable" : "current",
    });
    if (!locks.current.pendingFocus) refreshApps();
    setMessage({ text: `Saved version ${String(receipt.version)}.` });
  }

  async function attach(screenId: string, signal: AbortSignal) {
    if (!saved || edited) {
      setMessage({ text: "Save the draft before attaching.", error: true });
      return;
    }
    const { operationId } = writeIdentity("attach", saved.appId, [saved.rev, screenId]);
    const { rev } = await api.attachScreenRef(saved.appId, {
      expectedRev: saved.rev,
      operationId,
      screenId,
    });
    if (signal.aborted) return;
    pendingWrite.current = null;
    setAccessCheckGen(null);
    setSaved({ ...saved, rev });
    setMessage({ text: "App attached to screen." });
  }

  const run = (task: Task) => {
    if (busy || pendingReload || locks.current.owners.size || !form.current) return;
    if (readOnly && task !== "preview") return;
    const scopedApp = task !== "preview" || !edited ? saved : undefined;
    const data = new FormData(form.current);
    const read = (name: string) => {
      const value = data.get(name);
      return typeof value === "string" ? value.trim() : "";
    };
    setMessage(undefined);
    if (task === "preview") clear();
    startTransition(async () => {
      const controller = new AbortController();
      activeTask.current = controller;
      const { signal } = controller;
      const aborted = () => signal.aborted;
      setLock("composer", true);
      try {
        if (task === "preview")
          await runPreview(
            {
              issuers: read("issuers")
                .split(/\s*,\s*/)
                .filter(Boolean),
              period: read("period") || null,
              cutoffDate: read("cutoffDate") || null,
            },
            signal,
          );
        else if (task === "save") await save(saved?.appId ?? read("appId"), signal);
        else await attach(read("screenId"), signal);
      } catch (failure) {
        if (aborted()) return;
        if (task !== "preview" && api.definitiveAppFailure(failure)) pendingWrite.current = null;
        if (scopedApp && api.appUnavailableMask(failure)) {
          if (task === "save") {
            invalidateSaved(scopedApp.appId);
            return;
          }
          const outcome = await recheckSavedApp(scopedApp, signal);
          if (outcome === "handled" || aborted()) return;
          if (outcome === "inconclusive") {
            setMessage({ error: true, text: RECHECK_INCONCLUSIVE });
            return;
          }
        }
        onAccessError(failure);
        setMessage({
          text:
            task === "attach" && api.appUnavailableMask(failure)
              ? "This screen is unavailable. Check the Screen ID and try again."
              : api.appFailureMessage(failure, `Could not ${task} the app. Try again.`),
          error: true,
        });
      } finally {
        activeTask.current = null;
        setLock("composer", false);
      }
    });
  };

  const composerForm = (
    <form
      key={draftKey}
      ref={form}
      hidden={view !== "Composer"}
      onChange={(event) => {
        clear();
        const input = event.target;
        if (!(input instanceof HTMLInputElement)) return;
        const task = pendingWrite.current?.task;
        if (
          (input.name === "screenId" && task === "attach") ||
          (input.name === "appId" && task === "create") ||
          (input.name === "title" && task !== "attach")
        )
          pendingWrite.current = null;
      }}
      aria-label="App composer"
      className="max-h-96 overflow-auto border-t border-border-hairline bg-surface-card p-3 text-small"
      onSubmit={(event) => {
        event.preventDefault();
      }}
    >
      <fieldset disabled={busy || !!pendingReload} className="grid min-w-0 gap-3">
        <div className="grid gap-2 sm:grid-cols-3">
          <ComposerSelect
            label="Saved apps"
            options={[["", "New draft"], ...appTitles]}
            onChange={selectApp}
            value={id}
          />
          <Input key={id} label="App ID" name="appId" defaultValue={id} isReadOnly={!!id} />
          <Input label="Title" name="title" value={title} onChange={setTitle} maxLength={120} />
        </div>
        {id && <TemplateHolds clauses={heldClauses} />}
        {!restricted && (
          <details className="rounded-md border border-border-hairline p-2" open>
            <summary className="cursor-pointer font-semibold">Live capability catalogue</summary>
            <ComposerSelect
              label="Add a field"
              options={[["", "Choose a field"], ...fieldOptions]}
              onChange={addField}
            />
            <ul aria-label="Methods" className="mt-2 flex flex-wrap gap-2">
              {catalogue.value.methods.map((method) => (
                <li key={method.methodId} className="flex items-center gap-1">
                  {method.methodId} {badge(method.available ? method.verificationStatus : "Held")}
                </li>
              ))}
            </ul>
          </details>
        )}
        <ol aria-label="Block order" className="divide-y divide-border-hairline">
          {blocks.map((block, index) => (
            <li key={block.blockId} className="flex flex-wrap items-center gap-2 py-1">
              <span className="mr-auto">{blockLabel(block)}</span>
              <Action
                label="Move Up"
                disabled={index === 0}
                onPress={() => {
                  move(index, index - 1);
                }}
              />
              <Action
                label="Move Down"
                disabled={index === blocks.length - 1}
                onPress={() => {
                  move(index, index + 1);
                }}
              />
            </li>
          ))}
        </ol>
        <div className="grid gap-2 sm:grid-cols-3">
          <Input label="Issuers" name="issuers" placeholder="issuer_a, issuer_b, issuer_c" />
          <Input label="Period" name="period" />
          <Input label="Cutoff date (UTC)" name="cutoffDate" placeholder="2026-12-29T12:00:00Z" />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={restricted}
              onChange={(event) => {
                setRestricted(event.target.checked);
              }}
            />
            Simulate restricted viewer
          </label>
          <TaskAction task="preview" label="Run preview" run={run} disabled={!blocks.length} />
        </div>
        {preview && (
          <SourcePreview result={preview} blockOrder={blocks.map(({ blockId }) => blockId)} />
        )}
        <div className="flex flex-wrap items-end gap-2">
          <TaskAction task="save" label={saveLabel} run={run} disabled={disabled.save} />
          <Action
            label="Drop draft"
            onPress={() => {
              pendingWrite.current = null;
              reset(archived ? undefined : saved);
            }}
          />
          <Input className="max-w-48" label="Screen ID" name="screenId" />
          <TaskAction task="attach" label="Attach to screen" run={run} disabled={disabled.attach} />
        </div>
      </fieldset>
    </form>
  );
  const listedSaved = id ? apps.find((app) => app.appId === id) : undefined;
  const activePointer = !saved
    ? undefined
    : accessCheckGen !== null || !!listing.error
      ? null
      : listedSaved && listedSaved.rev > saved.rev
        ? { version: listedSaved.version, rev: listedSaved.rev }
        : { version: saved.version, rev: saved.rev, liveStatus: saved.liveStatus };
  const sharing = {
    app: saved ?? null,
    activePointer,
    onReloadApp: loadApp,
    onBusyChange: onSharingBusy,
    onCloned: refreshAndCheckApps,
    onRecheckSource: saved ? (signal: AbortSignal) => recheckSavedApp(saved, signal) : undefined,
    onAccessError,
    onUnavailable: invalidateSaved,
    refreshTick,
  };
  return (
    <>
      <div role="group" aria-label="App views" className="flex flex-wrap gap-2 p-2">
        {VIEWS.map((label) => (
          <Button
            key={label}
            color="secondary"
            size="sm"
            aria-pressed={view === label}
            isDisabled={mutating}
            className="aria-pressed:bg-surface-subtle"
            onPress={() => {
              setView(label);
              if (label === "Sharing & Versions") setSharingOpened(true);
              if (label === "Templates") setTemplatesOpened(true);
              if (label === "Trial-3 Grid") setSafeAlternativeLabel("");
            }}
          >
            {label}
          </Button>
        ))}
      </div>
      {message && <p role={message.error ? "alert" : "status"}>{message.text}</p>}
      {pendingReload && <p role="status">Reloading the saved app…</p>}
      {catalogue.error && <p role="alert">The capability catalogue could not be refreshed.</p>}
      {listingAlert}
      {composerForm}
      {templatesOpened && (
        <div hidden={view !== "Templates"}>
          <AppTemplatesPanel
            busy={busy || !!pendingReload}
            loadTemplates={loadTemplates}
            onBusyChange={onTemplatesBusy}
            onAccessError={onAccessError}
            onOpenApp={openCreated}
            onOpenSafeAlternative={(label) => {
              setSafeAlternativeLabel(label);
              setView("Trial-3 Grid");
            }}
          />
        </div>
      )}
      <div hidden={view !== "Trial-3 Grid"}>
        {safeAlternativeLabel && (
          <p role="status" className={TRIAL_NOTE}>
            {safeAlternativeLabel}. LL-2 remains held.
          </p>
        )}
        <TrialGridPanel
          key={draftKey}
          definition={safeAlternativeLabel ? SAFE_TRIAL_DEFINITION : definition}
          onAccessError={onAccessError}
        />
      </div>
      {sharingOpened && (
        <div hidden={view !== "Sharing & Versions"}>
          <AppSharingPanel {...sharing} busy={busy || mutating || !!pendingReload} />
        </div>
      )}
    </>
  );
}

function previewRevisionChanged(result: AppPreview, app: SavedApp) {
  return (
    (result.appVersion !== undefined && result.appVersion !== app.version) ||
    (result.appRev !== undefined && result.appRev !== app.rev)
  );
}

type Task = "preview" | "save" | "attach";
type TaskActionProps = { task: Task; run: (task: Task) => void; label: string; disabled: boolean };
const TaskAction = ({ task, run, label, disabled }: TaskActionProps) => (
  <Action label={label} onPress={run.bind(null, task)} disabled={disabled} />
);
const Action = ({
  label,
  onPress,
  disabled = false,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) => (
  <Button size="sm" color="secondary" isDisabled={disabled} onPress={onPress}>
    {label}
  </Button>
);
type Option = [value: string, label: string];
const ComposerSelect = ({
  label,
  options,
  onChange,
  value = "",
}: {
  label: string;
  options: Option[];
  onChange: (value: string) => void;
  value?: string;
}) => (
  <label className="grid gap-1">
    {label}
    <select
      value={value}
      className="rounded-md border border-border-hairline bg-surface-card px-2 py-1.5"
      onChange={(event) => {
        onChange(event.target.value);
      }}
    >
      {options.map(([id, text]) => (
        <option key={id} value={id}>
          {text}
        </option>
      ))}
    </select>
  </label>
);
const badge = (text: string) => (
  <Badge size="sm" color="gray">
    {text}
  </Badge>
);

function previewValue(row: AppPreview["blocks"][number]["rows"][number]) {
  const { displayText, valueText, currency, scale, unit } = row;
  const parts = [currency, valueText, scale === "1" ? "" : scale, unit === currency ? "" : unit];
  return displayText ?? (valueText == null ? "—" : parts.filter(Boolean).join(" "));
}

function SourcePreview({ result, blockOrder }: { result: AppPreview; blockOrder: string[] }) {
  const { blocks, liveStatus, migrationPreview, completionStatus } = result;
  const notRun = completionStatus === "not_run";
  const changes = notRun ? Object.entries(migrationPreview?.fieldChanges ?? {}) : [];
  const unavailable = blocks.find((block) => block.status === "unavailable");
  const available = blocks.filter((block) => block.status !== "unavailable");
  const byId = new Map(available.map((block) => [block.blockId, block]));
  const ordered = [...new Set([...blockOrder, ...byId.keys()])].flatMap((id) => byId.get(id) ?? []);
  return (
    <section aria-label="Source Preview" className="grid min-w-0 gap-2">
      <h3 className="font-semibold">Source Preview</h3>
      <p role="status">Model calls: {result.modelCalls}</p>
      {badge(result.completionLabel)}
      {notRun && liveStatus && badge(LIVE_LABELS[liveStatus])}
      {changes.map(([field, [before, after]]) => (
        <p key={field}>{`${field}: ${before ?? "—"} → ${after ?? "—"}`}</p>
      ))}
      {unavailable && <p>{unavailable.message}</p>}
      {ordered.map(({ blockId, rows, cohortMedian, calculationBasis: basis, warnings }) => (
        <div key={blockId} className="min-w-0 wrap-anywhere border-t border-border-hairline pt-2">
          <h4 className="font-medium">{blockId}</h4>
          <ul>
            {rows.map((row, index) => (
              <li key={index} className="flex flex-wrap items-center gap-2">
                <span>{row.issuerId}</span>
                <span>{previewValue(row)}</span>
                {row.period && <span>{row.period}</span>}
                {badge(row.status.replaceAll("_", " "))}
              </li>
            ))}
          </ul>
          {cohortMedian != null && <p>Cohort median: {cohortMedian}</p>}
          {basis && (
            <p>
              {[
                `Basis: ${String(basis.includedIssuerCount)} of ${String(basis.totalIssuerCount)} issuers`,
                [basis.period, basis.unit, basis.scale, basis.currency].filter(Boolean).join(", "),
                basis.excludedCount > 0 && `Excluded: ${String(basis.excludedCount)}`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          )}
          {basis?.exclusions.map(({ issuerId, period, reason }, index) => (
            <p key={index} className="break-words">
              {issuerId}
              {period && ` (${period})`}: {reason.replaceAll("_", " ")}
            </p>
          ))}
          {warnings.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
        </div>
      ))}
    </section>
  );
}
