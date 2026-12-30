import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { RequestError } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { SavedApp } from "./appsApi";

export type SourceRecheck = "valid" | "handled" | "inconclusive";
export const RECHECK_INCONCLUSIVE = "Could not confirm app access. Try again.";

type SharingProps<App = SavedApp> = {
  app: App;
  onReloadApp: (appId: string, signal: AbortSignal) => Promise<void>;
  onBusyChange: (mutating: boolean) => void;
  onCloned?: (newAppId: string) => void;
  onAccessError?: (failure: unknown) => void;
  onUnavailable?: (appId: string) => void;
  onRecheckSource?: (signal: AbortSignal) => Promise<SourceRecheck>;
  activePointer?: { version: number; rev: number; liveStatus?: SavedApp["liveStatus"] } | null;
  refreshTick?: number;
  busy?: boolean;
};
type Notice = { text: string; error?: true };
type Run = (
  request: (signal: AbortSignal) => Promise<string>,
  onAmbiguous404?: (signal: AbortSignal) => boolean | Promise<boolean>,
) => Promise<void>;
const HOLD_CODE = "sharing_held_pending_d04a";
const HOLD_NOTICE =
  "Template sharing is currently held pending D04a approval. Existing shares can still be inspected or revoked, and templates can be cloned privately.";
function read(data: FormData, name: string) {
  const value = data.get(name);
  return typeof value === "string" ? value.trim() : "";
}
function wholeNumber(value: string) {
  const number = Number(value);
  return /^\d+$/.test(value) && Number.isSafeInteger(number) ? number : NaN;
}
const REFUSALS: Partial<Record<number, string>> = {
  404: "unavailable",
  409: "app_exists",
  422: "invalid_app_id",
};
function refusal(error: unknown) {
  if (error instanceof RequestError && REFUSALS[error.status] === error.message)
    return `${String(error.status)} ${error.message}`;
  return api.appFailureMessage(error, "The app request could not be completed. Try again.");
}

export function AppSharingPanel({ app, ...props }: SharingProps<SavedApp | null>) {
  if (!app) return <p className="p-3 text-small">Save or open an app first.</p>;
  return <SharingDetails key={`${app.appId}:${app.accessRole ?? "owner"}`} app={app} {...props} />;
}
const aborted = (signal: AbortSignal) => signal.aborted;
function SharingDetails({
  app,
  onReloadApp,
  onBusyChange,
  onCloned,
  onAccessError,
  onUnavailable,
  onRecheckSource,
  activePointer,
  refreshTick = 0,
  busy = false,
}: SharingProps) {
  const { appId, accessRole = "owner" } = app;
  const [rollbackRev, setRollbackRev] = useState(0);
  const pointer =
    activePointer === undefined
      ? { version: app.version, rev: app.rev, liveStatus: app.liveStatus }
      : activePointer;
  const current = pointer && pointer.rev >= rollbackRev ? pointer : undefined;
  const version = current?.version;
  const activeRev = current?.rev;
  const liveStatus = current?.liveStatus;
  const heading = version === undefined ? appId : `${appId} v${String(version)}`;
  const [notice, setNotice] = useState<Notice>();
  const [held, setHeld] = useState(false);
  const pendingClone = useRef<{ sourceAppId: string; newAppId: string; operationId: string }>(null);
  const pendingRollback = useRef<{
    expectedRev: number;
    targetVersion: number;
    operationId: string;
  }>(null);
  const lifetime = useRef<{ signal: AbortSignal; busy: boolean }>(null);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = { signal: controller.signal, busy: false };
    return () => {
      controller.abort();
      onBusyChange(false);
    };
  }, [onBusyChange]);
  const onSavedError = useCallback(
    (failure: unknown) => {
      if (api.appUnavailableMask(failure) && onUnavailable) {
        onUnavailable(appId);
        return true;
      }
      onAccessError?.(failure);
      return false;
    },
    [appId, onAccessError, onUnavailable],
  );
  const run: Run = async (request, onAmbiguous404) => {
    const active = lifetime.current;
    if (busy || !active || active.busy || aborted(active.signal)) return;
    active.busy = true;
    onBusyChange(true);
    setNotice(undefined);
    try {
      const text = await request(active.signal);
      if (!aborted(active.signal)) setNotice({ text });
    } catch (error) {
      if (aborted(active.signal)) return;
      if (onAmbiguous404 && api.appUnavailableMask(error)) {
        if ((await onAmbiguous404(active.signal)) || aborted(active.signal)) return;
      } else if (onSavedError(error)) return;
      if (error instanceof RequestError && error.status === 409 && error.message === HOLD_CODE)
        setHeld(true);
      else setNotice({ error: true, text: refusal(error) });
    } finally {
      active.busy = false;
      if (!aborted(active.signal)) onBusyChange(false);
    }
  };
  function rollback(targetVersion: number) {
    if (activeRev === undefined) return;
    void run(async (signal) => {
      const pending = pendingRollback.current;
      const body =
        pending?.expectedRev === activeRev && pending.targetVersion === targetVersion
          ? pending
          : { targetVersion, expectedRev: activeRev, operationId: crypto.randomUUID() };
      pendingRollback.current = body;
      const result = await api.rollbackApp(appId, body).catch((failure: unknown) => {
        if (api.definitiveAppFailure(failure)) pendingRollback.current = null;
        throw failure;
      });
      pendingRollback.current = null;
      if (!signal.aborted) {
        setRollbackRev(result.rev);
        await onReloadApp(appId, signal);
      }
      return `Rolled back to v${String(result.version)}.`;
    });
  }
  return (
    <section
      aria-label="Sharing and versions"
      className="grid max-h-96 gap-4 overflow-auto border-t border-border-hairline bg-surface-card p-3 text-small"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="wrap-anywhere font-semibold">{heading}</h3>
        <Badge size="sm">{accessRole}</Badge>
        {liveStatus !== undefined && (
          <Badge size="sm" color={liveStatus === "current" ? "success" : "warning"}>
            {liveStatus}
          </Badge>
        )}
      </header>
      {notice && <p role={notice.error ? "alert" : "status"}>{notice.text}</p>}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const newAppId = read(new FormData(event.currentTarget), "newAppId");
          void run(
            async (signal) => {
              const pending = pendingClone.current;
              const operationId =
                pending?.sourceAppId === appId && pending.newAppId === newAppId
                  ? pending.operationId
                  : crypto.randomUUID();
              pendingClone.current = { sourceAppId: appId, newAppId, operationId };
              const copy = await api
                .cloneApp(appId, { newAppId, operationId })
                .catch((error: unknown) => {
                  if (api.definitiveAppFailure(error)) pendingClone.current = null;
                  throw error;
                });
              pendingClone.current = null;
              if (!signal.aborted) onCloned?.(copy.appId);
              return `Cloned to ${copy.appId} v${String(copy.version)}`;
            },
            async (signal) => {
              if (onRecheckSource) {
                const outcome = await onRecheckSource(signal);
                if (signal.aborted || outcome === "handled") return true;
                if (outcome === "valid") return false;
                setNotice({ error: true, text: RECHECK_INCONCLUSIVE });
                return true;
              }
              try {
                await api.getApp(appId, signal);
                return false;
              } catch (recheck) {
                if (signal.aborted) return true;
                if (api.appUnavailableMask(recheck)) return onSavedError(recheck);
                if (api.appPermissionDenied(recheck))
                  return onSavedError(recheck) || api.appPermissionDenied(recheck);
                setNotice({ error: true, text: RECHECK_INCONCLUSIVE });
                return true;
              }
            },
          );
        }}
      >
        <Input
          className="max-w-56"
          label="New private app ID"
          name="newAppId"
          isRequired
          onChange={(value) => {
            if (pendingClone.current?.newAppId !== value.trim()) pendingClone.current = null;
          }}
        />
        <Button type="submit" size="sm" color="secondary" isDisabled={busy}>
          Clone to private copy
        </Button>
      </form>
      {accessRole === "owner" && (
        <OwnerControls
          {...{ app, version, busy, held, run, rollback, refreshTick, onSavedError }}
        />
      )}
    </section>
  );
}
type OwnerProps = {
  app: SavedApp;
  version: number | undefined;
  busy: boolean;
  held: boolean;
  run: Run;
  rollback: (targetVersion: number) => void;
  refreshTick: number;
  onSavedError: (failure: unknown) => void;
};
const action = (label: string, onPress: () => void, disabled: boolean) => (
  <Button size="sm" color="secondary" isDisabled={disabled} onPress={onPress}>
    {label}
  </Button>
);
function OwnerControls({
  app,
  version,
  busy,
  held,
  run,
  rollback,
  refreshTick,
  onSavedError,
}: OwnerProps) {
  const { appId } = app;
  const [invalidShare, setInvalidShare] = useState(false);
  const shares = useResource(
    useMemo(() => api.listAppShares.bind(null, appId), [appId]),
    {
      clearOnRetry: true,
      onError: onSavedError,
    },
  );
  const versions = useResource(
    useMemo(() => api.listAppVersions.bind(null, app.appId), [app]),
    {
      clearOnRetry: true,
      onError: onSavedError,
    },
  );
  const { retry: refreshShares } = shares;
  const { retry: refreshVersions } = versions;
  const lastRefresh = useRef(refreshTick);
  useEffect(() => {
    if (lastRefresh.current === refreshTick) return;
    lastRefresh.current = refreshTick;
    refreshShares();
    refreshVersions();
  }, [refreshTick, refreshShares, refreshVersions]);
  const rollbackDisabled = busy || !!versions.error;
  function mutateShare(
    request: () => Promise<unknown>,
    text: string,
    onAmbiguous404?: Parameters<Run>[1],
  ) {
    void run(async (signal) => {
      await request();
      if (!signal.aborted) refreshShares();
      return text;
    }, onAmbiguous404);
  }
  const revoke = (shareId: string) => {
    mutateShare(
      () => api.revokeAppShare(appId, shareId),
      "Share revoked.",
      () => {
        refreshShares();
        return false;
      },
    );
  };
  return (
    <>
      <section className="grid gap-2 border-t border-border-hairline pt-3">
        <h4 className="font-semibold">App shares</h4>
        {shares.error && (
          <div className="flex flex-wrap items-center gap-2">
            <p role="alert">Shares could not be loaded.</p>
            {action("Retry shares", shares.retry, busy)}
          </div>
        )}
        {!shares.error && !shares.value && <p role="status">Loading shares…</p>}
        {shares.value?.shares.length === 0 && <p>No shares yet.</p>}
        {!!shares.value?.shares.length && (
          <ul className="divide-y divide-border-hairline" aria-label="Shares">
            {shares.value.shares.map(({ shareId, recipientId, deskId, grantedVersion, status }) => (
              <li key={shareId} className="flex flex-wrap items-center gap-2 py-1">
                <span>
                  Recipient {recipientId} · Desk {deskId} · v{grantedVersion}
                </span>
                <Badge size="sm">{status}</Badge>
                {status === "active" &&
                  action("Revoke", revoke.bind(null, shareId), busy || !!shares.error)}
              </li>
            ))}
          </ul>
        )}
        {held && <p role="alert">{HOLD_NOTICE}</p>}
        {invalidShare && <p role="alert">Enter a desk ID and valid whole numbers.</p>}
        <form
          className="grid items-end gap-2 sm:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            const value = read.bind(null, new FormData(event.currentTarget));
            const requestedVersion = value("version");
            const recipientId = wholeNumber(value("recipientId"));
            const expectedRosterRev = wholeNumber(value("rosterRev"));
            const grantedVersion = requestedVersion ? wholeNumber(requestedVersion) : undefined;
            const deskId = value("deskId");
            const validVersion = grantedVersion === undefined || grantedVersion > 0;
            const valid = !!deskId && recipientId > 0 && expectedRosterRev >= 0 && validVersion;
            setInvalidShare(!valid);
            if (!valid) return;
            const body = { recipientId, deskId, expectedRosterRev, grantedVersion };
            mutateShare(() => api.shareApp(appId, body), "Read-only version shared.");
          }}
        >
          <Input label="Recipient ID" name="recipientId" inputMode="numeric" isRequired />
          <Input label="Desk ID" name="deskId" isRequired />
          <Input label="Expected roster rev" name="rosterRev" inputMode="numeric" isRequired />
          <Input label="Version (optional)" name="version" inputMode="numeric" />
          <Button type="submit" size="sm" color="secondary" className="w-fit" isDisabled={busy}>
            Share read-only version
          </Button>
        </form>
      </section>
      <section className="grid gap-2 border-t border-border-hairline pt-3">
        <h4 className="font-semibold">Version history</h4>
        {versions.error && <p role="alert">Versions could not be loaded.</p>}
        {!versions.error && !versions.value && <p role="status">Loading versions…</p>}
        {versions.value && (
          <ul className="divide-y divide-border-hairline" aria-label="Versions">
            {versions.value.versions.map(({ version: target }) => (
              <li key={target} className="flex flex-wrap items-center gap-2 py-1">
                <span>v{target}</span>
                {version !== undefined &&
                  (target === version ? (
                    <Badge size="sm">Active</Badge>
                  ) : (
                    action("Roll back pointer", rollback.bind(null, target), rollbackDisabled)
                  ))}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
