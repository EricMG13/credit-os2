import { useEffect, useState } from "react";
import { Button } from "@/components/base/buttons/button";

import { profileName, readAccount, type Account } from "./account";

function signOutFailure(status: number) {
  if (status === 401) return "Your session has ended. Sign in again.";
  return "You could not be signed out. Try again.";
}

function assign(path: string) {
  window.location.assign(path);
}

const PROFILE_GUIDANCE: Record<Account["profile_type"], string> = {
  reader: "Can inspect published reports and Coverage cohorts.",
  analyst: "Can prepare, review, and submit capped runs.",
  admin: "Full run preparation and governance access.",
};

export function AccountControl({
  enabled = true,
  navigate = assign,
}: {
  enabled?: boolean;
  navigate?: (path: string) => void;
}) {
  const [account, setAccount] = useState<Account | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    readAccount(controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setAccount(result);
        setLoaded(true);
        if (!result) setMessage("Your account could not be loaded. Refresh to try again.");
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setLoaded(true);
        setMessage("Your account could not be loaded. Refresh to try again.");
      });
    return () => {
      controller.abort();
    };
  }, [enabled]);

  if (!enabled) return null;

  const signOut = async () => {
    if (busy) return;
    setMessage("");
    setBusy(true);
    try {
      const response = await fetch("/auth/sign-out", { method: "POST" });
      if (!response.ok) {
        setMessage(signOutFailure(response.status));
        return;
      }
      navigate("/sign-in");
    } catch {
      setMessage("You could not be signed out. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const label =
    loaded && account
      ? `${account.display_name} · ${profileName(account.profile_type)}`
      : "Account";

  return (
    <div className="relative flex min-h-[var(--cs-control-h)] shrink-0 items-center">
      <Button
        className="outline-focus-ring"
        size="sm"
        color="secondary"
        aria-expanded={open}
        aria-controls="account-controls"
        onPress={() => {
          setOpen((value) => !value);
        }}
      >
        {label}
      </Button>
      <section
        id="account-controls"
        aria-label="Account controls"
        hidden={!open}
        className="cs-ops-popover absolute top-full right-0 z-30 mt-2 w-80 p-4"
      >
        {loaded && account ? (
          <>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-small font-semibold text-[var(--cs-ink)]">
                  {account.display_name}
                </p>
                <p className="mt-0.5 text-caption text-[var(--cs-ink-secondary)]">
                  {PROFILE_GUIDANCE[account.profile_type]}
                </p>
              </div>
              <span className="cs-ops-pill cs-ops-pill-accent shrink-0">
                {profileName(account.profile_type)} profile
                {account.local ? " · Local work-PC mode" : ""}
              </span>
            </div>
            <div className="mt-3 flex items-center justify-between gap-2 border-t border-[var(--cs-border)] pt-3">
              {account.profile_type === "admin" && (
                <a
                  href="/admin"
                  className="text-caption font-semibold text-[var(--cs-accent)] no-underline hover:underline"
                >
                  Admin console
                </a>
              )}
              {!account.local && (
                <Button
                  color="tertiary"
                  size="sm"
                  onPress={() => {
                    void signOut();
                  }}
                  isDisabled={busy}
                >
                  Sign out
                </Button>
              )}
            </div>
          </>
        ) : (
          <p role="status" className="text-small text-[var(--cs-ink-secondary)]">
            {loaded
              ? "Your account could not be loaded. Refresh to try again."
              : "Loading account…"}
          </p>
        )}
        {message && (
          <p role="alert" className="mt-3 text-small text-[var(--cs-ink-secondary)]">
            {message}
          </p>
        )}
      </section>
    </div>
  );
}
