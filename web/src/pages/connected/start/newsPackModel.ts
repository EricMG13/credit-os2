import { useEffect, useEffectEvent, useRef, useState } from "react";
import {
  deleteNewsPackRunLocal,
  previewNewsPack,
  updateNewsPackSelection,
  uploadNewsPackRunLocal,
  type NewsPackLookback,
  type NewsPackPreviewRequest,
  type NewsPackState,
} from "../api";
import { asSentence, errorText } from "../useResource";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_EML_BYTES = 1_500_000;
const MAX_ENVELOPE_BYTES = 2_097_152;
const RESERVED_PACK_NAMES = new Set([
  "_news_pack.json",
  "news_pack_sealed.json",
  "news_pack_view.json",
]);

export const LOOKBACK_OPTIONS = [
  { key: "3M", label: "3M" },
  { key: "6M", label: "6M" },
  { key: "1Y", label: "1Y" },
  { key: "2Y", label: "2Y" },
  { key: "since_prior_run", label: "Since prior run" },
] as const;

type NewsPackOptions = {
  sid?: string;
  issuer: string;
  issuerName?: string;
  aliases?: string[];
  borrowerName?: string;
  ticker?: string;
  asOf: string;
  priorAsOf?: string | null;
  enabled: boolean;
  generation: number;
  busy?: boolean;
  ensureDraft: () => Promise<string>;
  edit: (work: () => Promise<void>) => Promise<void>;
  onChanged: () => void;
};

type Preview = {
  generation: number;
  key: string;
  state?: NewsPackState;
  error?: string;
};

function localFileProblem(file: File): string | undefined {
  const name = file.name.toLowerCase();
  if (RESERVED_PACK_NAMES.has(name))
    return `${file.name} is reserved for the server-generated News Pack.`;
  if (name.endsWith(".msg"))
    return `${file.name} is an Outlook .msg file. Export it as .eml or import_envelope/1 .json and try again.`;
  if (!name.endsWith(".eml") && !name.endsWith(".json"))
    return `${file.name} is not supported. Choose a .eml or .json file.`;
  const eml = name.endsWith(".eml");
  if (file.size > (eml ? MAX_EML_BYTES : MAX_ENVELOPE_BYTES))
    return `${file.name} exceeds the ${eml ? "1.5 MB" : "2 MiB"} limit for run-local emails.`;
}

function validDate(value: string) {
  if (!DATE_RE.test(value) || value.startsWith("0000")) return false;
  const parsed = new Date(value);
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value;
}

export function useNewsPackController({
  sid,
  issuer,
  issuerName = "",
  aliases = [],
  borrowerName = "",
  ticker = "",
  asOf,
  priorAsOf,
  enabled,
  generation,
  busy,
  ensureDraft,
  edit,
  onChanged,
}: NewsPackOptions) {
  const [reload, setReload] = useState(0);
  const [choice, setChoice] = useState<{ generation: number; value: NewsPackLookback }>();
  const [preview, setPreview] = useState<Preview>();
  const [saved, setSaved] = useState<{
    generation: number;
    key: string;
    reload: number;
    state: NewsPackState;
  }>();
  const [editError, setEditError] = useState("");
  const pending = useRef<{ key: string; result: Promise<NewsPackState | undefined> } | undefined>(
    undefined,
  );
  const unconfirmedWrite = useRef<{ generation: number; id: string } | null>(null);
  const prior = priorAsOf && validDate(priorAsOf) && priorAsOf <= asOf ? priorAsOf : null;
  const picked = choice?.generation === generation ? choice.value : "1Y";
  const lookback = picked === "since_prior_run" && !prior ? "1Y" : picked;
  const contextReady = Boolean(issuer.trim()) && validDate(asOf);
  const selectionKey = (id: string, window: NewsPackLookback, issuerId = issuer) =>
    JSON.stringify([generation, id, query(window, issuerId)]);
  const previewKey = (id: string, window: NewsPackLookback) =>
    JSON.stringify([selectionKey(id, window), reload]);
  const key = sid && enabled && contextReady ? previewKey(sid, lookback) : "";
  const current = preview?.key === key ? preview : undefined;
  const loading = Boolean(key && !current);
  const state = current?.state;
  const savedPack = saved?.generation === generation ? saved : undefined;
  const previousState = preview?.generation === generation ? preview.state : undefined;
  const held = state ?? savedPack?.state ?? previousState;
  const deselectedIds = held?.deselected_item_ids ?? [];
  const isBusy = busy || loading;

  function query(window: NewsPackLookback, issuerId = issuer): NewsPackPreviewRequest {
    const slug = issuerId.trim();
    const defaultName = /^[a-z0-9]+(?:[-_]+[a-z0-9]+)+$/.test(slug)
      ? slug.replace(/[-_]+/g, " ")
      : slug;
    const name = issuerName.trim();
    return {
      issuer: {
        issuer_id: issuerId,
        canonical_name: name || defaultName,
        aliases: !name && defaultName !== slug ? [...new Set([...aliases, slug])] : aliases,
        tickers: ticker ? [ticker] : [],
        legal_borrower_names: borrowerName ? [borrowerName] : [],
      },
      as_of: asOf,
      lookback_preset: window,
      prior_as_of: window === "since_prior_run" ? prior : null,
    };
  }

  const readPreview = useEffectEvent((id: string, signal: AbortSignal) =>
    previewNewsPack(id, query(lookback), signal),
  );

  useEffect(() => {
    if (!loading || !sid) return;
    const controller = new AbortController();
    const result = readPreview(sid, controller.signal).then(
      (next) => {
        if (controller.signal.aborted) return;
        setPreview({ generation, key, state: next });
        return next;
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        setPreview({ generation, key, error: asSentence(errorText(failure)) });
        return undefined;
      },
    );
    // Review may have started with an earlier render and still need this settled result.
    pending.current = { key, result };
    return () => {
      controller.abort();
    };
  }, [loading, generation, key, sid]);

  async function change(work: () => Promise<void>) {
    if (isBusy) return;
    await edit(async () => {
      setEditError("");
      try {
        await work();
      } catch (failure) {
        setEditError((validation) =>
          [validation, asSentence(errorText(failure))].filter(Boolean).join(" "),
        );
      }
    });
  }

  async function startPreview() {
    await change(async () => {
      if (!contextReady) throw new Error("Enter an issuer ID and as-of date first.");
      if (sid) setReload((count) => count + 1);
      else await ensureDraft();
    });
  }

  function recordSaved(id: string, next: NewsPackState, issuerId = issuer) {
    const window = next.lookback_preset;
    setSaved({ generation, key: selectionKey(id, window, issuerId), reload, state: next });
    if (next.as_of === asOf && issuerId === issuer)
      setPreview({ generation, key: previewKey(id, window), state: next });
  }

  async function writePack(id: string, request: () => Promise<NewsPackState>) {
    const attempt = { generation, id };
    unconfirmedWrite.current = attempt;
    const next = await request();
    if (unconfirmedWrite.current === attempt) unconfirmedWrite.current = null;
    return next;
  }

  async function saveSelection(
    id: string,
    window: NewsPackLookback,
    deselected: string[],
    issuerId = issuer,
  ) {
    const next = await writePack(id, () =>
      updateNewsPackSelection(id, {
        ...query(window, issuerId),
        deselected_item_ids: deselected,
      }),
    );
    recordSaved(id, next, issuerId);
  }

  async function selectLookback(window: NewsPackLookback) {
    if (window === lookback) return;
    await change(async () => {
      const id = await ensureDraft();
      await saveSelection(id, window, deselectedIds);
      setChoice({ generation, value: window });
      onChanged();
    });
  }

  async function toggleItem(itemId: string, selected: boolean) {
    if (!sid || !state) return;
    await change(async () => {
      const deselected = new Set(state.deselected_item_ids);
      if (selected) deselected.delete(itemId);
      else deselected.add(itemId);
      await saveSelection(sid, lookback, [...deselected]);
      onChanged();
    });
  }

  function savedForPreview(id: string) {
    return savedPack?.key === selectionKey(id, lookback) && savedPack.reload === reload;
  }

  async function attach(files: FileList | File[] | null) {
    await change(async () => {
      const incoming = Array.from(files ?? []);
      const problems = incoming.map(localFileProblem);
      const valid = incoming.filter((_, index) => !problems[index]);
      setEditError(problems.filter(Boolean).join(" "));
      if (valid.length > 0) {
        if (!contextReady) throw new Error("Enter an issuer ID and as-of date first.");
        const id = await ensureDraft();
        if (!state || (savedPack && !savedForPreview(id))) {
          await saveSelection(id, lookback, deselectedIds);
          onChanged();
        }
        for (const file of valid) {
          recordSaved(id, await writePack(id, () => uploadNewsPackRunLocal(id, file)));
          onChanged();
        }
      }
    });
  }

  async function remove(itemId: string) {
    if (!sid) return;
    await change(async () => {
      const next = await writePack(sid, () => deleteNewsPackRunLocal(sid, itemId));
      if (savedPack && !savedForPreview(sid)) {
        // DELETE preserves the stored selection, which can predate this preview.
        setSaved({ ...savedPack, state: next });
        setReload((count) => count + 1);
      } else {
        recordSaved(sid, next);
      }
      onChanged();
    });
  }

  async function settle(id: string, issuerId: string) {
    if (!enabled || !contextReady) return;
    const sameSelection = savedPack?.key === selectionKey(id, lookback, issuerId);
    const write = unconfirmedWrite.current;
    const unconfirmed = write?.generation === generation && write.id === id;
    if (sameSelection && savedPack.reload === reload && !unconfirmed) return;

    const request = pending.current;
    const ready =
      state ??
      (request && request.key === previewKey(id, lookback) ? await request.result : undefined);
    if (!ready && (unconfirmed || sameSelection)) {
      throw new Error(current?.error ?? "Refresh the news pack before reviewing the run.");
    }
    // A failed preview can leave document intake usable only if no stale pack would be reviewed.
    if (ready || (savedPack && !sameSelection))
      await saveSelection(
        id,
        lookback,
        ready?.deselected_item_ids ?? savedPack?.state.deselected_item_ids ?? [],
        issuerId,
      );
  }

  return {
    lookback,
    prior,
    loading,
    isBusy,
    state,
    contextReady,
    settle,
    attachments: held?.run_local_attachments ?? [],
    error: current?.error,
    editError,
    startPreview,
    selectLookback,
    toggleItem,
    attach,
    remove,
  };
}

export type NewsPackView = ReturnType<typeof useNewsPackController>;
