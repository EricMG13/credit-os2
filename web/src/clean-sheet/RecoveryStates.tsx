import { ArrowRight, Compass03, Lock01 } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { CleanErrorState } from "./Limitations";

/**
 * Clean-sheet branded 404 recovery page preserving the expected missing-route headings,
 * description, and direct recovery links.
 */
export function PageNotFound({ readOnly }: { readOnly: boolean }) {
  return (
    <div className="cs-ops-page">
      <section
        aria-labelledby="missing-page-heading"
        className="cs-ops-card mx-auto mt-4 w-full max-w-3xl"
      >
        <div className="flex flex-col gap-4">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex size-10 items-center justify-center rounded-[var(--cs-radius-control)] border border-[var(--cs-accent-edge)] bg-[var(--cs-accent-soft)] text-[var(--cs-accent)]">
              <Compass03 aria-hidden className="size-5" />
            </span>
            <span className="cs-ops-pill">404 · Address not matched</span>
          </div>
          <h1
            id="missing-page-heading"
            className="cs-heading font-display text-h1 text-[var(--cs-ink)]"
          >
            Page not found
          </h1>
          <p className="reading-copy text-body text-[var(--cs-ink-secondary)]">
            This address has no page. The link may be mistyped, or the report may have been renamed.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Button href="/">Open the Library</Button>
            {!readOnly && (
              <Button href="/runs" color="secondary">
                Open Run activity
              </Button>
            )}
          </div>
        </div>
        <div className="mt-6 grid grid-cols-1 gap-3 border-t border-[var(--cs-border)] pt-5 sm:grid-cols-2">
          <a href="/coverage" className="cs-ops-dest min-h-0 p-4">
            <div className="flex flex-col gap-0.5">
              <span className="text-small font-semibold text-[var(--cs-ink)]">Coverage</span>
              <span className="text-caption text-[var(--cs-ink-secondary)]">
                Relative-value issuer table
              </span>
            </div>
            <ArrowRight aria-hidden className="size-4 shrink-0 text-[var(--cs-accent)]" />
          </a>
          <a href="/landing" className="cs-ops-dest min-h-0 p-4">
            <div className="flex flex-col gap-0.5">
              <span className="text-small font-semibold text-[var(--cs-ink)]">
                Platform overview
              </span>
              <span className="text-caption text-[var(--cs-ink-secondary)]">
                Explore Credit OS workspaces
              </span>
            </div>
            <ArrowRight aria-hidden className="size-4 shrink-0 text-[var(--cs-accent)]" />
          </a>
        </div>
      </section>
    </div>
  );
}

function hasAsciiControlChar(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code < 0x20 || code === 0x7f) return true;
  }
  return false;
}

function sanitizeReturnPath(returnTo?: string): string | undefined {
  if (!returnTo) return undefined;
  if (!returnTo.startsWith("/") || returnTo.startsWith("//")) return undefined;
  if (returnTo.includes("\\") || hasAsciiControlChar(returnTo)) return undefined;
  try {
    const parsed = new URL(returnTo, "http://localhost");
    if (parsed.origin !== "http://localhost" || parsed.pathname.startsWith("//")) return undefined;
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    // Reject malformed URL paths by failing closed to undefined.
    return undefined;
  }
}

/**
 * Clean-sheet session expiry recovery card directing the user back to `/auth/start` while
 * optionally showing a sanitized local return path in reader guidance.
 */
export function SessionExpiredRecovery({
  returnTo,
  local = false,
}: {
  returnTo?: string;
  /** Local work-PC mode has no sign-in page: the device signs in on its own, so Reload is the way back. */
  local?: boolean;
}) {
  const safeReturn = sanitizeReturnPath(returnTo);

  return (
    <section
      aria-labelledby="session-expired-heading"
      className="cs-ops-card mx-auto mt-6 max-w-xl"
    >
      <div className="flex flex-col gap-3">
        <span className="inline-flex size-10 items-center justify-center rounded-[var(--cs-radius-control)] border border-[var(--cs-accent-edge)] bg-[var(--cs-accent-soft)] text-[var(--cs-accent)]">
          <Lock01 aria-hidden className="size-5" />
        </span>
        <h2
          id="session-expired-heading"
          className="cs-heading font-display text-h2 text-[var(--cs-ink)]"
        >
          Your session has ended
        </h2>
        <p className="reading-copy text-small text-[var(--cs-ink-secondary)]">
          {local
            ? "This device signs in automatically. Reload the page to continue."
            : "Sign in again with your work account to continue where you left off."}
          {safeReturn && !local ? ` After signing in, return to ${safeReturn}.` : ""}
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          {local ? (
            <Button
              onPress={() => {
                window.location.reload();
              }}
            >
              Reload
            </Button>
          ) : (
            <>
              <Button href="/auth/start">Sign in again</Button>
              <Button href="/sign-in" color="secondary">
                Open sign-in page
              </Button>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

/** Clean-sheet offline / service-unreachable recovery panel built on CleanErrorState. */
export function OfflineRecovery({
  onRetry,
  isRetrying = false,
}: {
  onRetry?: () => void | Promise<void>;
  isRetrying?: boolean;
}) {
  return (
    <div className="mx-auto mt-6 max-w-2xl">
      <CleanErrorState
        title="The service cannot be reached"
        description="Check that the Credit OS service is running on this workstation, then try again."
        onRetry={onRetry}
        isRetrying={isRetrying}
      />
    </div>
  );
}
