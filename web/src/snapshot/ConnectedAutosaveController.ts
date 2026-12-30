import { CONNECTED_SNAPSHOT_ID, safeJsonForScriptTag } from "./engines/saveFinalizedHtml";
import type { AnalystState } from "./types";

export type AutosaveStatus =
  "pending" | "saving" | "saved" | "conflict" | "stale" | "forbidden" | "unavailable" | "error";

const SAVE_DELAY_MS = 500;
const UNSAFE_PATH = /\.\.|%2f|%5c|\\/i;
const OVERRIDE_HEADER =
  /^(x-(http-method(-override)?|method-override|original-url|rewrite-url)|authorization|cookie)$/i;

function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function revisionKey(value: unknown): string | null {
  if (typeof value === "number" && Number.isSafeInteger(value) && value > 0) return String(value);
  return typeof value === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(value) ? value : null;
}

function readConfig(script: HTMLElement) {
  if (script.tagName !== "SCRIPT" || script.getAttribute("type") !== "application/json") {
    throw new Error("Invalid Snapshot autosave configuration");
  }
  const { endpoint, csrfHeader, csrfToken, revisionId, version, runDigest } = record(
    JSON.parse(script.textContent) as unknown,
  );
  const id = revisionKey(revisionId);
  if (
    typeof endpoint !== "string" ||
    !/^\/(?!\/)[a-zA-Z0-9._~/-]+$/.test(endpoint) ||
    UNSAFE_PATH.test(endpoint) ||
    typeof csrfHeader !== "string" ||
    !/^X-[A-Za-z0-9-]+$/.test(csrfHeader) ||
    OVERRIDE_HEADER.test(csrfHeader) ||
    typeof csrfToken !== "string" ||
    csrfToken.trim() === "" ||
    id === null ||
    typeof version !== "number" ||
    !Number.isSafeInteger(version) ||
    version < 1 ||
    typeof runDigest !== "string" ||
    !/^[0-9a-f]{64}$/.test(runDigest)
  ) {
    throw new Error("Invalid Snapshot autosave configuration");
  }
  const url = new URL(endpoint, window.location.href);
  if (
    !/^https?:$/.test(url.protocol) ||
    url.origin !== window.location.origin ||
    url.pathname !== endpoint ||
    UNSAFE_PATH.test(decodeURIComponent(url.pathname)) ||
    !url.pathname.endsWith(`/${id}`)
  ) {
    throw new Error("Invalid Snapshot autosave endpoint");
  }
  const headers = new Headers({ "Content-Type": "application/json", [csrfHeader]: csrfToken });
  return { url, headers, version, runDigest };
}

type SaveFailure = "conflict" | "stale" | "forbidden" | "error";

async function writeDraft(
  config: ReturnType<typeof readConfig>,
  body: string,
  signal: AbortSignal,
): Promise<{ id: string; version: number } | SaveFailure> {
  const response = await fetch(config.url.href, {
    method: "POST",
    mode: "same-origin",
    credentials: "same-origin",
    redirect: "error",
    headers: config.headers,
    signal,
    body: `{"base_version":${String(config.version)},"analyst_state":${body}}`,
  });
  if (response.status === 401 || response.status === 403) return "forbidden";
  if (!response.ok && response.status !== 409) return "error";
  const payload = record((await response.json()) as unknown);
  if (response.status === 409) {
    if (payload["error"] === "version_conflict") return "conflict";
    return payload["error"] === "stale_run" ? "stale" : "error";
  }
  const id = revisionKey(payload["id"]);
  const version = payload["version"];
  if (id === null || version !== config.version + 1 || !Number.isSafeInteger(version)) {
    return "error";
  }
  if (payload["run_digest"] !== config.runDigest) return "stale";
  return { id, version };
}

export function startConnectedAutosave(report: (status: AutosaveStatus) => void) {
  const script = document.getElementById(CONNECTED_SNAPSHOT_ID);
  if (script === null) return null;
  let config: ReturnType<typeof readConfig>;
  try {
    config = readConfig(script);
  } catch {
    console.error("Snapshot config invalid");
    report("unavailable");
    return null;
  }
  const lifetime = new window.AbortController();
  let timer: number | undefined;
  let pending: string | null = null;
  let active = false;
  let failure: SaveFailure | null = null;

  function warnOnUnload(event: BeforeUnloadEvent) {
    event.preventDefault();
  }

  function schedule() {
    window.clearTimeout(timer);
    if (active || failure !== null || pending === null) return;
    report("pending");
    timer = window.setTimeout(() => {
      void save();
    }, SAVE_DELAY_MS);
  }

  async function save() {
    if (pending === null) return;
    const submitted = pending;
    active = true;
    report("saving");
    const result = await writeDraft(config, submitted, lifetime.signal).catch((): SaveFailure => {
      if (!lifetime.signal.aborted) console.error("Snapshot autosave failed");
      return "error";
    });
    if (lifetime.signal.aborted) return;
    active = false;
    if (typeof result === "string") {
      failure = result;
      report(result);
      return;
    }
    const path = config.url.pathname;
    config.url.pathname = path.slice(0, path.lastIndexOf("/") + 1) + result.id;
    config.version = result.version;
    if (pending === submitted) {
      pending = null;
      window.removeEventListener("beforeunload", warnOnUnload);
      report("saved");
      window.dispatchEvent(
        new CustomEvent("credit-snapshot-revision-saved", {
          detail: { revisionId: result.id, version: result.version },
        }),
      );
    } else {
      schedule();
    }
  }
  script.dataset.autosaveActive = "1";
  return {
    change(state: AnalystState) {
      const serialized = safeJsonForScriptTag(state);
      if (pending === serialized) return;
      pending = serialized;
      window.addEventListener("beforeunload", warnOnUnload);
      schedule();
    },
    retry() {
      if (failure !== "error") return;
      failure = null;
      schedule();
    },
    dispose() {
      delete script.dataset.autosaveActive;
      window.clearTimeout(timer);
      window.removeEventListener("beforeunload", warnOnUnload);
      lifetime.abort();
    },
  };
}
