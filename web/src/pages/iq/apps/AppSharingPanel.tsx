import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { RequestError } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { SavedApp } from "./appsApi";

type SharingProps<App = SavedApp> = {
  app: App;
  onReloadApp: (appId: string, signal: AbortSignal) => Promise<void>;
  onBusyChange: (mutating: boolean) => void;
  composerBusy?: boolean;
};
type Notice = { text: string; error?: true };
type Run = (request: (signal: AbortSignal) => Promise<Notice>) => void;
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
  return "The app request could not be completed.";
}

export function AppSharingPanel({ app, ...props }: SharingProps<SavedApp | null>) {
  if (!app) return <p className="p-3 text-small">Save or open an app first.</p>;
  return <SharingDetails key={`${app.appId}:${app.accessRole ?? "owner"}`} app={app} {...props} />;
}

function SharingDetails({ app, onReloadApp, onBusyChange, composerBusy }: SharingProps) {
  const { appId, accessRole = "owner", liveStatus, rev } = app;
  const [rollbackRev, setRollbackRev] = useState(0);
  const version = rev >= rollbackRev ? app.version : undefined;
  const heading = version === undefined ? appId : `${appId} v${String(version)}`;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>();
  const [held, setHeld] = useState(false);
  const lifetime = useRef<{ signal: AbortSignal; busy: boolean }>(null);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = { signal: controller.signal, busy: false };
    return () => {
      controller.abort();
      onBusyChange(false);
    };
  }, [onBusyChange]);

  const run: Run = (request) => {
    const active = lifetime.current;
    if (composerBusy || !active || active.busy || active.signal.aborted) return;
    active.busy = true;
    setBusy(true);
    onBusyChange(true);
    setNotice(undefined);
    void (async () => {
      try {
        const result = await request(active.signal);
        if (!active.signal.aborted) setNotice(result);
      } catch (error) {
        if (active.signal.aborted) return;
        if (error instanceof RequestError && error.status === 409 && error.message === HOLD_CODE)
          setHeld(true);
        else setNotice({ error: true, text: refusal(error) });
      } finally {
        if (!active.signal.aborted) {
          active.busy = false;
          setBusy(false);
          onBusyChange(false);
        }
      }
    })();
  };

  function rollback(targetVersion: number) {
    run(async (signal) => {
      const operationId = crypto.randomUUID();
      const result = await api.rollbackApp(appId, { targetVersion, expectedRev: rev, operationId });
      const text = `Rolled back to v${String(result.version)}`;
      if (signal.aborted) return { text };
      setRollbackRev(result.rev);
      try {
        await onReloadApp(appId, signal);
        return { text: `${text}.` };
      } catch {
        return { error: true, text: `${text}, but failed to reload live status.` };
      }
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
        {version !== undefined && (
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
          run(async () => {
            const copy = await api.cloneApp(appId, { newAppId, operationId: crypto.randomUUID() });
            return { text: `Cloned to ${copy.appId} v${String(copy.version)}` };
          });
        }}
      >
        <Input className="max-w-56" label="New private app ID" name="newAppId" isRequired />
        <Button type="submit" size="sm" color="secondary" isDisabled={busy || composerBusy}>
          Clone to private copy
        </Button>
      </form>
      {accessRole === "owner" && (
        <OwnerControls {...{ appId, version, busy: busy || !!composerBusy, held, run, rollback }} />
      )}
    </section>
  );
}

type OwnerProps = {
  appId: string;
  version: number | undefined;
  busy: boolean;
  held: boolean;
  run: Run;
  rollback: (targetVersion: number) => void;
};

const action = (label: string, onPress: () => void, disabled: boolean) => (
  <Button size="sm" color="secondary" isDisabled={disabled} onPress={onPress}>
    {label}
  </Button>
);

function OwnerControls({ appId, version, busy, held, run, rollback }: OwnerProps) {
  const [invalidShare, setInvalidShare] = useState(false);
  const shares = useResource(useMemo(() => api.listAppShares.bind(null, appId), [appId]));
  const versions = useResource(useMemo(() => api.listAppVersions.bind(null, appId), [appId]));
  function mutateShare(request: () => Promise<unknown>, text: string) {
    run(async (signal) => {
      await request();
      if (!signal.aborted) shares.retry();
      return { text };
    });
  }
  const revoke = (shareId: string) => {
    mutateShare(() => api.revokeAppShare(appId, shareId), "Share revoked.");
  };
  return (
    <>
      <section className="grid gap-2 border-t border-border-hairline pt-3">
        <h4 className="font-semibold">App shares</h4>
        {shares.error && <p role="alert">Shares could not be loaded.</p>}
        {!shares.error && !shares.value && <p role="status">Loading shares…</p>}
        {shares.value?.shares.length === 0 && <p>No shares yet.</p>}
        {!!shares.value?.shares.length && (
          <ul className="divide-y divide-border-hairline" aria-label="Shares">
            {shares.value.shares.map((share) => (
              <li key={share.shareId} className="flex flex-wrap items-center gap-2 py-1">
                <span>
                  Recipient {share.recipientId} · Desk {share.deskId} · v{share.grantedVersion}
                </span>
                <Badge size="sm">{share.status}</Badge>
                {share.status === "active" &&
                  action(
                    "Revoke",
                    () => {
                      revoke(share.shareId);
                    },
                    busy,
                  )}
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
            const version = value("version");
            const recipientId = wholeNumber(value("recipientId"));
            const expectedRosterRev = wholeNumber(value("rosterRev"));
            const grantedVersion = version ? wholeNumber(version) : undefined;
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
                {target === version ? (
                  <Badge size="sm">Active</Badge>
                ) : (
                  action(
                    "Roll back pointer",
                    () => {
                      rollback(target);
                    },
                    busy || version === undefined,
                  )
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
