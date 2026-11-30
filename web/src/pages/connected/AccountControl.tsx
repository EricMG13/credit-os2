import { useEffect, useState } from "react";
import { Button } from "@/components/base/buttons/button";

import { profileName, readAccount, type Account } from "./account";

function passcodeFailure(status: number) {
  if (status === 401) return "Sign in first to use a passcode.";
  if (status === 403) return "That passcode was not accepted.";
  if (status === 429) return "Too many attempts. Try again later.";
  if (status === 400) return "Enter a valid passcode.";
  return "The passcode could not be checked. Try again.";
}

function signOutFailure(status: number) {
  if (status === 401) return "Your session has ended. Sign in again.";
  return "You could not be signed out. Try again.";
}

function redirectToSignIn() {
  window.location.assign("/sign-in");
}

const PROFILE_GUIDANCE: Record<Account["profile_type"], string> = {
  reader: "Can inspect published reports and Coverage cohorts.",
  analyst: "Can prepare, review, and submit capped runs.",
  admin: "Full run preparation and governance access.",
};

export function AccountControl({
  enabled = true,
  navigate = redirectToSignIn,
  onProfileUpdated,
}: {
  enabled?: boolean;
  navigate?: (path: string) => void;
  onProfileUpdated?: () => void;
}) {
  const [account, setAccount] = useState<Account | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [open, setOpen] = useState(false);
  const [passcode, setPasscode] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!enabled) return;
    let current = true;
    readAccount()
      .then((result) => {
        if (!current) return;
        setAccount(result);
        setLoaded(true);
        if (!result) setMessage("Your account could not be loaded. Refresh to try again.");
      })
      .catch(() => {
        if (!current) return;
        setLoaded(true);
        setMessage("Your account could not be loaded. Refresh to try again.");
      });
    return () => {
      current = false;
    };
  }, [enabled]);

  if (!enabled) return null;

  const submitPasscode = async () => {
    if (busy) return;
    const submitted = passcode;
    setPasscode("");
    setMessage("");
    setBusy(true);
    try {
      const response = await fetch("/auth/passcode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ passcode: submitted }),
      });
      if (!response.ok) {
        setMessage(passcodeFailure(response.status));
        return;
      }
      const updated = await readAccount();
      if (!updated) {
        setMessage("Your profile could not be refreshed. Refresh to try again.");
        return;
      }
      setAccount(updated);
      setMessage("Profile updated.");
      onProfileUpdated?.();
    } catch {
      setMessage("The passcode could not be checked. Try again.");
    } finally {
      setBusy(false);
    }
  };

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
            <div className="flex items-start justify-between gap-2 border-b border-[var(--cs-border)] pb-3">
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
            {!account.local && (
              <form
                className="mt-3.5 grid gap-3"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitPasscode();
                }}
              >
                <label className="grid gap-1.5 text-small font-medium text-[var(--cs-ink)]">
                  Access passcode
                  <input
                    autoComplete="off"
                    className="min-h-9 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] bg-[var(--cs-surface)] px-3 text-body text-[var(--cs-ink)] outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
                    type="password"
                    value={passcode}
                    onChange={(event) => {
                      setPasscode(event.currentTarget.value);
                    }}
                    disabled={busy}
                  />
                </label>
                <p className="text-caption text-[var(--cs-ink-muted)]">
                  Enter the Analyst or Admin code from your administrator.
                </p>
                <Button
                  type="submit"
                  size="sm"
                  isLoading={busy}
                  isDisabled={busy || passcode.length === 0}
                >
                  Use passcode
                </Button>
              </form>
            )}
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
