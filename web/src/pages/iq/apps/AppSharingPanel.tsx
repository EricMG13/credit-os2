import { useCallback, useEffect, useRef, useState, useTransition } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { RequestError } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { SavedApp } from "./appsApi";

type SharingProps = { app: SavedApp | null; onReloadApp?: (appId: string) => void };
type Pointer = Pick<SavedApp, "version" | "rev">;
type Run = <T>(request: () => Promise<T>, onSuccess: (result: T) => string) => void;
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

function refusal(error: unknown) {
  if (error instanceof RequestError) {
    const { status, message } = error;
    if (
      (status === 404 && message === "unavailable") ||
      (status === 409 && message === "app_exists") ||
      (status === 422 && message === "invalid_app_id")
    )
      return `${String(status)} ${message}`;
  }
  return "The app request could not be completed.";
}

export function AppSharingPanel({ app, onReloadApp }: SharingProps) {
  if (!app) return <p className="p-3 text-small">Save or open an app first.</p>;
  const role = app.accessRole ?? "owner";
  return <SharingDetails key={`${app.appId}:${role}`} app={app} onReloadApp={onReloadApp} />;
}

function SharingDetails({ app, onReloadApp }: SharingProps & { app: SavedApp }) {
  const { appId, accessRole = "owner", liveStatus } = app;
  const [pointer, setPointer] = useState<Pointer>();
  const { version, rev } = pointer && pointer.rev > app.rev ? pointer : app;
  const [busy, startTransition] = useTransition();
  const [notice, setNotice] = useState<{ text: string; error?: true }>();
  const [held, setHeld] = useState(false);
  const lifetime = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => {
      controller.abort();
    };
  }, []);

  const run: Run = (request, onSuccess) => {
    const signal = lifetime.current?.signal;
    if (busy || !signal || signal.aborted) return;
    setNotice(undefined);
    startTransition(async () => {
      try {
        const result = await request();
        if (!signal.aborted) setNotice({ text: onSuccess(result) });
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof RequestError && error.status === 409 && error.message === HOLD_CODE)
          setHeld(true);
        else setNotice({ error: true, text: refusal(error) });
      }
    });
  };

  return (
    <section
      aria-label="Sharing and versions"
      className="grid max-h-96 gap-4 overflow-auto border-t border-border-hairline bg-surface-card p-3 text-small"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="wrap-anywhere font-semibold">
          {appId} v{version}
        </h3>
        <Badge size="sm">{accessRole}</Badge>
        <Badge size="sm" color={liveStatus === "current" ? "success" : "warning"}>
          {liveStatus}
        </Badge>
      </header>
      {notice && <p role={notice.error ? "alert" : "status"}>{notice.text}</p>}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const newAppId = read(new FormData(event.currentTarget), "newAppId");
          run(
            () => api.cloneApp(appId, { newAppId, operationId: crypto.randomUUID() }),
            (result) => `Cloned to ${result.appId} v${String(result.version)}`,
          );
        }}
      >
        <Input className="max-w-56" label="New private app ID" name="newAppId" isRequired />
        <Button type="submit" size="sm" color="secondary" isDisabled={busy}>
          Clone to private copy
        </Button>
      </form>
      {accessRole === "owner" && (
        <OwnerControls
          appId={appId}
          version={version}
          busy={busy}
          held={held}
          run={run}
          rollback={(targetVersion) => {
            run(
              () =>
                api.rollbackApp(appId, {
                  targetVersion,
                  expectedRev: rev,
                  operationId: crypto.randomUUID(),
                }),
              (result) => {
                setPointer(result);
                onReloadApp?.(appId);
                return `Rolled back to v${String(result.version)}.`;
              },
            );
          }}
        />
      )}
    </section>
  );
}

type OwnerProps = {
  appId: string;
  version: number;
  busy: boolean;
  held: boolean;
  run: Run;
  rollback: (targetVersion: number) => void;
};

function OwnerControls({ appId, version, busy, held, run, rollback }: OwnerProps) {
  const [invalidShare, setInvalidShare] = useState(false);
  const shares = useResource(
    useCallback((signal: AbortSignal) => api.listAppShares(appId, signal), [appId]),
  );
  const versions = useResource(
    useCallback((signal: AbortSignal) => api.listAppVersions(appId, signal), [appId]),
  );
  const refresh = (message: string) => () => {
    shares.retry();
    return message;
  };
  const revoke = (shareId: string) => {
    run(() => api.revokeAppShare(appId, shareId), refresh("Share revoked."));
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
                {share.status === "active" && (
                  <Button
                    size="sm"
                    color="secondary"
                    isDisabled={busy}
                    onPress={revoke.bind(null, share.shareId)}
                  >
                    Revoke
                  </Button>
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
            const data = new FormData(event.currentTarget);
            const version = read(data, "version");
            const recipientId = wholeNumber(read(data, "recipientId"));
            const expectedRosterRev = wholeNumber(read(data, "expectedRosterRev"));
            const grantedVersion = version ? wholeNumber(version) : undefined;
            const deskId = read(data, "deskId");
            const valid =
              !!deskId &&
              recipientId > 0 &&
              expectedRosterRev >= 0 &&
              (grantedVersion === undefined || grantedVersion > 0);
            setInvalidShare(!valid);
            if (!valid) return;
            const body = {
              recipientId,
              deskId,
              expectedRosterRev,
              ...(grantedVersion === undefined ? {} : { grantedVersion }),
            };
            run(() => api.shareApp(appId, body), refresh("Read-only version shared."));
          }}
        >
          <Input label="Recipient ID" name="recipientId" inputMode="numeric" isRequired />
          <Input label="Desk ID" name="deskId" isRequired />
          <Input
            label="Expected roster rev"
            name="expectedRosterRev"
            inputMode="numeric"
            isRequired
          />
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
                  <Button
                    size="sm"
                    color="secondary"
                    isDisabled={busy}
                    onPress={rollback.bind(null, target)}
                  >
                    Roll back pointer
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
