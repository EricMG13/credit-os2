import { useEffect, useState } from "react";
import {
  deleteNewsPackRunLocal,
  previewNewsPack,
  RequestError,
  updateNewsPackSelection,
  uploadNewsPackRunLocal,
  type NewsPackLookback,
  type NewsPackPreviewRequest,
  type NewsPackState,
} from "../api";
import { asSentence, errorText } from "../useResource";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const RUN_LOCAL_MAX_BYTES = 2 * 1024 * 1024;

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
  borrowerName?: string;
  ticker?: string;
  asOf: string;
  priorAsOf?: string | null;
  enabled: boolean;
  visible: boolean;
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
  unavailable?: boolean;
  error?: string;
};

function localFileProblem(file: File): string | undefined {
  const name = file.name.toLowerCase();
  if (name.endsWith(".msg"))
    return `${file.name} is an Outlook .msg file. Export it as .eml or import_envelope/1 .json and try again.`;
  if (!name.endsWith(".eml") && !name.endsWith(".json"))
    return `${file.name} is not supported. Choose a .eml or .json file.`;
  if (file.size > RUN_LOCAL_MAX_BYTES)
    return `${file.name} exceeds the 2 MiB limit for run-local emails.`;
}

function previewUnavailable(failure: unknown) {
  // Older deployments can lack this optional preview. Leave document intake usable.
  return failure instanceof RequestError && [404, 501, 503].includes(failure.status);
}

export function useNewsPackController({
  sid,
  issuer,
  issuerName = "",
  borrowerName = "",
  ticker = "",
  asOf,
  priorAsOf,
  enabled,
  visible,
  generation,
  busy,
  ensureDraft,
  edit,
  onChanged,
}: NewsPackOptions) {
  const [started, setStarted] = useState<number>();
  const [reload, setReload] = useState(0);
  const [choice, setChoice] = useState<{ generation: number; value: NewsPackLookback }>();
  const [preview, setPreview] = useState<Preview>();
  const [saved, setSaved] = useState<{ generation: number; key: string; state: NewsPackState }>();
  const [editError, setEditError] = useState("");
  const prior = priorAsOf && DATE_RE.test(priorAsOf) && priorAsOf < asOf ? priorAsOf : null;
  const picked = choice?.generation === generation ? choice.value : "1Y";
  const lookback = picked === "since_prior_run" && !prior ? "1Y" : picked;
  const priorInQuery = lookback === "since_prior_run" ? prior : null;
  const contextReady = Boolean(issuer.trim()) && DATE_RE.test(asOf);
  const keyFor = (id: string, window: NewsPackLookback) =>
    JSON.stringify([
      generation,
      id,
      issuer,
      issuerName,
      borrowerName,
      ticker,
      asOf,
      window,
      window === "since_prior_run" ? prior : null,
      reload,
    ]);
  const key = sid && enabled && contextReady ? keyFor(sid, lookback) : "";
  const current = preview?.key === key ? preview : undefined;
  const pendingKey = visible && started === generation ? key : "";
  const loading = Boolean(pendingKey && !current);
  const state = current?.state;
  const savedPack = saved?.generation === generation ? saved : undefined;
  const previousState = preview?.generation === generation ? preview.state : undefined;
  const held = state ?? savedPack?.state ?? previousState;
  const deselectedIds = held?.deselected_item_ids ?? [];
  const isBusy = busy || loading;

  function query(window: NewsPackLookback, issuerId = issuer): NewsPackPreviewRequest {
    return {
      issuer: issuerId,
      as_of: asOf,
      lookback_preset: window,
      prior_as_of: window === "since_prior_run" ? prior : null,
    };
  }

  function entity() {
    return { canonical_name: issuerName || issuer, borrower_name: borrowerName, ticker };
  }

  useEffect(() => {
    if (!loading || !sid) return;
    const controller = new AbortController();
    void previewNewsPack(
      sid,
      { issuer, as_of: asOf, lookback_preset: lookback, prior_as_of: priorInQuery },
      { canonical_name: issuerName || issuer, borrower_name: borrowerName, ticker },
      controller.signal,
    ).then(
      (next) => {
        if (!controller.signal.aborted) setPreview({ generation, key: pendingKey, state: next });
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        const outcome = previewUnavailable(failure)
          ? { unavailable: true }
          : { error: asSentence(errorText(failure)) };
        setPreview({ generation, key: pendingKey, ...outcome });
      },
    );
    return () => {
      controller.abort();
    };
  }, [
    loading,
    generation,
    pendingKey,
    sid,
    issuer,
    issuerName,
    borrowerName,
    ticker,
    asOf,
    lookback,
    priorInQuery,
  ]);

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
      await ensureDraft();
      setStarted(generation);
      setReload((count) => count + 1);
    });
  }

  function recordSaved(id: string, next: NewsPackState) {
    const nextKey = keyFor(id, next.lookback_preset);
    setSaved({ generation, key: nextKey, state: next });
    if (next.as_of === asOf) setPreview({ generation, key: nextKey, state: next });
  }

  async function saveSelection(
    id: string,
    window: NewsPackLookback,
    deselected: string[],
    issuerId = issuer,
  ) {
    const next = await updateNewsPackSelection(
      id,
      { ...query(window, issuerId), deselected_item_ids: deselected },
      entity(),
    );
    recordSaved(id, next);
  }

  async function selectLookback(window: NewsPackLookback) {
    if (window === lookback) return;
    await change(async () => {
      const id = await ensureDraft();
      await saveSelection(id, window, deselectedIds);
      setStarted(generation);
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

  async function attach(files: FileList | File[] | null) {
    await change(async () => {
      const incoming = Array.from(files ?? []);
      const problems = incoming.map(localFileProblem);
      const valid = incoming.filter((_, index) => !problems[index]);
      setEditError(problems.filter(Boolean).join(" "));
      if (valid.length > 0) {
        if (!contextReady) throw new Error("Enter an issuer ID and as-of date first.");
        const id = await ensureDraft();
        if (!state || (savedPack && savedPack.key !== key)) {
          await saveSelection(id, lookback, deselectedIds);
          onChanged();
        }
        for (const file of valid) {
          recordSaved(id, await uploadNewsPackRunLocal(id, file));
          onChanged();
        }
        setStarted(generation);
      }
    });
  }

  async function remove(itemId: string) {
    if (!sid) return;
    await change(async () => {
      const next = await deleteNewsPackRunLocal(sid, itemId);
      setSaved({ generation, key: savedPack?.key ?? key, state: next });
      if (state) {
        setPreview({
          generation,
          key,
          state: { ...state, run_local_attachments: next.run_local_attachments },
        });
      }
      onChanged();
    });
  }

  async function settle(id: string, issuerId: string) {
    // A preview is read-only. Before requesting a summary, persist the window and selection
    // the analyst reviewed. An unvisited or unavailable optional preview leaves intake usable.
    if (
      enabled &&
      contextReady &&
      held &&
      (savedPack?.key !== keyFor(id, lookback) || issuerId !== issuer)
    ) {
      await saveSelection(id, lookback, deselectedIds, issuerId);
    }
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
    unavailable: current?.unavailable,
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
