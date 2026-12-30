import { useCallback, useEffect, useMemo, useRef, useState, useTransition } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { AppBlock, AppDefinition, AppPreview, SavedApp } from "./appsApi";
import { AppSharingPanel } from "./AppSharingPanel";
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
const LIVE_LABELS = {
  obsolete_capability_schema: "Obsolete capability schema",
  unverified_migration_required: "Unverified migration required",
  capability_unavailable: "Unavailable under current access",
};

export function AppComposerPanel({ viewerId }: { viewerId?: number }) {
  const [revision, setRevision] = useState(0);
  const onRevalidate = useCallback(() => {
    setRevision((n) => n + 1);
  }, []);
  const key = `${String(viewerId ?? "")}:${String(revision)}`;
  return <Composer key={key} onRevalidate={onRevalidate} />;
}

type Writer = "composer" | "sharing" | "templates";
function Composer({ onRevalidate }: { onRevalidate: () => void }) {
  const locks = useRef({ owners: new Set<Writer>(), pendingFocus: false });
  useEffect(() => {
    const revalidate = (event: Event) => {
      if (event.type !== "focus" && document.visibilityState !== "visible") return;
      if (locks.current.owners.size) locks.current.pendingFocus = true;
      else onRevalidate();
    };
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", revalidate);
    return () => {
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", revalidate);
    };
  }, [onRevalidate]);
  const catalogue = useResource(api.getAppCatalogue);
  const listing = useResource(api.listApps);
  const refreshCatalogue = catalogue.retry;
  const refreshApps = listing.retry;
  const form = useRef<HTMLFormElement>(null);
  const [draftKey, setDraftKey] = useState(0);
  const [saved, setSaved] = useState<SavedApp>();
  const [createdApps, setCreatedApps] = useState<Record<string, string>>({});
  const [listSnapshot, setListSnapshot] = useState(listing.value);
  const [title, setTitle] = useState(DRAFT.title);
  const [blocks, setBlocks] = useState<AppBlock[]>([]);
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
  const setLock = useCallback(
    (writer: Writer, held: boolean) => {
      const active = locks.current;
      if (held) active.owners.add(writer);
      else if (!active.owners.delete(writer)) return;
      setMutating(active.owners.size > 0);
      if (!active.owners.size && active.pendingFocus) {
        active.pendingFocus = false;
        setPreview(undefined);
        refreshCatalogue();
        refreshApps();
        setLoadTemplates(() => api.listAppTemplates.bind(null));
      }
    },
    [refreshCatalogue, refreshApps],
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
  if (listSnapshot !== listing.value) {
    setListSnapshot(listing.value);
    setCreatedApps({});
  }
  if (catalogue.error || (!listing.value && listing.error))
    return <p role="alert">Apps could not be loaded.</p>;
  if (!catalogue.value || !listing.value) return <p role="status">Loading apps…</p>;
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
  const titles = Object.entries(createdApps);
  for (const { appId, title } of apps) titles.push([appId, title]);
  if (id) titles.push([id, base.title]);
  const appTitles = Object.fromEntries(titles.filter(([appId]) => !archivedIds.has(appId)));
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
  const clear = setPreview.bind(null, undefined);
  function reset(app?: SavedApp) {
    setSaved(app);
    setTitle(app?.definition.title ?? DRAFT.title);
    setBlocks(app?.definition.blocks ?? []);
    setDraftKey((key) => key + 1);
    setRestricted(false);
    setMessage(undefined);
    clear();
  }
  async function loadApp(id: string, signal?: AbortSignal, createFailure?: string) {
    const app = await api.getApp(id, signal).catch((error: unknown) => {
      if (!signal || signal.aborted) throw error;
      reset();
      setMessage({ error: true, text: createFailure ?? RELOAD_FAILURE });
      if (!createFailure) throw error;
    });
    if (!app || signal?.aborted) return;
    const ordered = [...app.definition.blocks].sort((a, b) => a.order - b.order);
    reset({ ...app, definition: { ...app.definition, blocks: ordered } });
  }
  async function openCreated(id: string, title: string, signal: AbortSignal, clauses: string[]) {
    setCreatedApps((created) => ({ ...created, [id]: title }));
    if (clauses.length) setTemplateHolds((holds) => new Map(holds).set(id, clauses));
    if (!locks.current.pendingFocus) refreshApps();
    await loadApp(id, signal, "The app was created. Reopen it from Saved apps to load it.");
    if (!signal.aborted) setView("Composer");
  }
  function selectApp(id: string) {
    clear();
    if (!id) {
      reset();
      return;
    }
    startTransition(async () => {
      try {
        await loadApp(id);
      } catch {
        setMessage({ text: "The selected app is unavailable.", error: true });
      }
    });
  }
  const move = (index: number, to: number) => () => {
    const ordered = [...blocks];
    const [block] = ordered.splice(index, 1);
    if (!block) return;
    ordered.splice(to, 0, block);
    setBlocks(ordered.map((item, order) => ({ ...item, order })));
    clear();
  };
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
    setBlocks([...blocks, block]);
    clear();
  }
  const run = (task: Task) => {
    if (busy || !form.current || (readOnly && task !== "preview")) return;
    if (locks.current.owners.size) return;
    const data = new FormData(form.current);
    const read = (name: string) => {
      const value = data.get(name);
      return typeof value === "string" ? value.trim() : "";
    };
    const edited = blocks !== base.blocks || title !== base.title;
    setMessage(undefined);
    if (task === "preview") clear();
    startTransition(async () => {
      try {
        if (task === "preview") {
          const target = saved && !edited ? { appId: saved.appId } : { definition };
          const issuerList = read("issuers");
          const bindings = {
            issuers: issuerList.split(/\s*,\s*/).filter(Boolean),
            period: read("period") || null,
            cutoffDate: read("cutoffDate") || null,
          };
          setPreview(await api.previewApp({ ...target, bindings, simulateRestricted: restricted }));
        } else if (task === "save") {
          const body = { definition, operationId: crypto.randomUUID() };
          setLock("composer", true);
          const receipt = saved
            ? await api.saveAppVersion(saved.appId, { ...body, expectedRev: saved.rev })
            : await api.createApp({ ...body, appId: read("appId") });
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
        } else if (saved && !edited) {
          const operationId = crypto.randomUUID();
          const screenId = read("screenId");
          const body = { expectedRev: saved.rev, operationId, screenId };
          setLock("composer", true);
          const { rev } = await api.attachScreenRef(saved.appId, body);
          setSaved({ ...saved, rev });
          setMessage({ text: "App attached to screen." });
        } else setMessage({ text: "Save the draft before attaching.", error: true });
      } catch {
        setMessage({ text: `Could not ${task} the app.`, error: true });
      } finally {
        if (task !== "preview") setLock("composer", false);
      }
    });
  };

  const composerForm = (
    <form
      key={draftKey}
      ref={form}
      hidden={view !== "Composer"}
      onChange={clear}
      aria-label="App composer"
      className="max-h-96 overflow-auto border-t border-border-hairline bg-surface-card p-3 text-small"
      onSubmit={(event) => {
        event.preventDefault();
      }}
    >
      <fieldset disabled={busy} className="grid min-w-0 gap-3">
        <div className="grid gap-2 sm:grid-cols-3">
          {select("Saved apps", [["", "New draft"], ...Object.entries(appTitles)], selectApp, id)}
          <Input key={id} label="App ID" name="appId" defaultValue={id} isReadOnly={!!id} />
          <Input label="Title" name="title" value={title} onChange={setTitle} maxLength={120} />
        </div>
        {id && <TemplateHolds clauses={heldClauses} />}
        {!restricted && (
          <details className="rounded-md border border-border-hairline p-2" open>
            <summary className="cursor-pointer font-semibold">Live capability catalogue</summary>
            {select("Add a field", [["", "Choose a field"], ...fieldOptions], addField)}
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
              {action("Move Up", move(index, index - 1), index === 0)}
              {action("Move Down", move(index, index + 1), index === blocks.length - 1)}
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
          {action("Drop draft", reset.bind(null, archived ? undefined : saved))}
          <Input className="max-w-48" label="Screen ID" name="screenId" />
          <TaskAction task="attach" label="Attach to screen" run={run} disabled={disabled.attach} />
        </div>
      </fieldset>
    </form>
  );
  const sharing = { app: saved ?? null, onReloadApp: loadApp, onBusyChange: onSharingBusy };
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
      {composerForm}
      {templatesOpened && (
        <div hidden={view !== "Templates"}>
          <AppTemplatesPanel
            busy={busy}
            loadTemplates={loadTemplates}
            onBusyChange={onTemplatesBusy}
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
        <TrialGridPanel definition={safeAlternativeLabel ? SAFE_TRIAL_DEFINITION : definition} />
      </div>
      {sharingOpened && (
        <div hidden={view !== "Sharing & Versions"}>
          <AppSharingPanel {...sharing} busy={busy || mutating} />
        </div>
      )}
    </>
  );
}

type Task = "preview" | "save" | "attach";
type TaskActionProps = { task: Task; run: (task: Task) => void; label: string; disabled: boolean };
const TaskAction = ({ task, run, label, disabled }: TaskActionProps) =>
  action(label, run.bind(null, task), disabled);
const action = (label: string, onPress: () => void, disabled = false) => (
  <Button size="sm" color="secondary" isDisabled={disabled} onPress={onPress}>
    {label}
  </Button>
);
type Option = [value: string, label: string];
const select = (label: string, options: Option[], change: (value: string) => void, value = "") => (
  <label className="grid gap-1">
    {label}
    <select
      value={value}
      className="rounded-md border border-border-hairline bg-surface-card px-2 py-1.5"
      onChange={(event) => {
        change(event.target.value);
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
