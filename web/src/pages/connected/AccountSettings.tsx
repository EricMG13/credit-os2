import { useEffect, useState } from "react";
import { PageHeader } from "../../shell/PageHeader";
import { TextLink } from "../run/TextLink";
import { profileName, readAccount } from "./account";
import { request } from "./api";
import { MarketFileSettings } from "./MarketFileSettings";
import { useResource } from "./useResource";

const sectionTitle = "font-display text-h3 text-text-primary";
const copy = "max-w-prose text-body text-text-secondary";
const link = "min-h-11 items-center";

function SignalPreferences({ signedIn }: { signedIn: boolean }) {
  return (
    <nav
      aria-labelledby="signal-preferences"
      className="grid gap-1 border-t border-border-hairline pt-5"
    >
      <h2 id="signal-preferences" className={sectionTitle}>
        Signal preferences
      </h2>
      <ul className="flex flex-wrap gap-x-6">
        <li>
          <TextLink href="/signal#/signal/main/settings/topics" className={link}>
            Topics
          </TextLink>
        </li>
        <li>
          <TextLink href="/signal#/signal/main/settings/notifications" className={link}>
            Notifications
          </TextLink>
        </li>
        {signedIn && (
          <li>
            <TextLink href="/signal#/signal/main/settings/digests" className={link}>
              Digests
            </TextLink>
          </li>
        )}
      </ul>
    </nav>
  );
}

async function readPendingCount(signal: AbortSignal): Promise<number> {
  const { pending } = await request<{ pending?: unknown }>(
    "/signal/api/admin/sources/pending-count",
    { signal },
  );
  if (typeof pending !== "number" || !Number.isSafeInteger(pending) || pending < 0)
    throw new Error("Pending source count unavailable.");
  return pending;
}

function Administration({ local }: { local: boolean }) {
  const { value: pending, error } = useResource(readPendingCount);
  const pendingText = error
    ? "Pending source count unavailable."
    : pending === undefined
      ? "Loading pending source count…"
      : `${String(pending)} awaiting review.`;
  return (
    <nav
      className="grid gap-2 border-t border-border-hairline pt-5"
      aria-labelledby="account-administration"
    >
      <h2 id="account-administration" className={sectionTitle}>
        Administration
      </h2>
      <ul className="grid divide-y divide-border-hairline">
        <li className="py-2">
          <TextLink href="/signal#/signal/main/settings/accounts" className={link}>
            Manage accounts
          </TextLink>
          <p className={copy}>
            {local
              ? "View this device’s account. Multi-user management requires Microsoft sign-in."
              : "Review registered accounts, change profiles and manage access."}
          </p>
        </li>
        <li className="py-2">
          <TextLink href="/signal#/signal/main/settings/pending-sources" className={link}>
            Review pending sources
          </TextLink>
          <p className={copy} role="status">
            {pendingText}
          </p>
        </li>
        <li className="py-2">
          <TextLink href="/signal#/signal/main/settings/ai" className={link}>
            View AI spend
          </TextLink>
          <p className={copy}>View Signal’s spending against its monthly AI cap.</p>
        </li>
      </ul>
    </nav>
  );
}

function SignedInSettings({ signal }: { signal: boolean }) {
  const { value: account, error } = useResource(readAccount);
  if (error || account === null)
    return <p role="alert">Your account could not be loaded. Refresh to try again.</p>;
  if (!account) return <p role="status">Loading account…</p>;
  const reader = account.profile_type === "reader";
  const admin = account.profile_type === "admin";
  return (
    <>
      <section className="grid min-w-0 gap-2" aria-labelledby="account-profile">
        <h2 id="account-profile" className={sectionTitle}>
          Your profile
        </h2>
        <p className="text-body font-semibold wrap-anywhere text-text-primary">
          {account.display_name} · {profileName(account.profile_type)}
        </p>
        {account.local && (
          <p className={copy}>Local work-PC mode. This device signs you in automatically.</p>
        )}
        {reader ? (
          <>
            <p className={copy}>
              You can read issuer reports and view run setup. Preparing and submitting a run
              requires Analyst or Admin access.
            </p>
            <p className={copy}>
              {account.local
                ? "This device’s profile is set by whoever starts the service."
                : "Ask your administrator for an Analyst code. Open the account menu under your name and enter it in Access passcode."}
            </p>
          </>
        ) : (
          <p className={copy}>
            Your profile permits you to prepare issuer runs. Where paid runs are enabled, review the
            summary and per-run spending cap before you submit.
          </p>
        )}
      </section>
      {signal && <SignalPreferences signedIn />}
      {signal && admin && <Administration local={account.local === true} />}
      {admin && <MarketFileSettings />}
      {!signal && admin && (
        <p className={copy}>Signal administration and the pending source count are unavailable.</p>
      )}
    </>
  );
}

export function AccountSettings({
  signIn,
  readOnly,
  signal,
  profileRevision,
}: {
  signIn: boolean;
  readOnly: boolean;
  signal: boolean;
  profileRevision: number;
}) {
  const [restores, setRestores] = useState(0);
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) setRestores((count) => count + 1);
    };
    window.addEventListener("pageshow", restore);
    return () => {
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  return (
    <div className="mx-auto grid w-full max-w-3xl gap-6 sm:mt-4">
      <PageHeader title="Account & settings" />
      {signIn && !readOnly ? (
        <SignedInSettings key={`${String(profileRevision)}-${String(restores)}`} signal={signal} />
      ) : (
        <>
          <section className="grid gap-2">
            <h2 className={sectionTitle}>{readOnly ? "Read-only preview" : "Sign-in is off"}</h2>
            <p className={copy}>
              {readOnly
                ? "You can browse saved issuer reports and coverage. Personal settings and run submission are unavailable in this preview."
                : "This workspace runs without a signed-in account. Personal profile and access settings are unavailable."}
            </p>
            <TextLink href="/" className={`w-fit ${link}`}>
              Open Library
            </TextLink>
          </section>
          {signal && !readOnly && <SignalPreferences signedIn={false} />}
        </>
      )}
    </div>
  );
}
