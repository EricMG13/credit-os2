import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ComponentType, ReactNode } from "react";
import { AlertCircle, AlertTriangle, BookOpen01, InfoCircle } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";

/** Module headers expose their limitations without repeating the module's text inline. */
export function LimitationsCount({
  subject,
  limitations,
  evidenceHref,
}: {
  subject: string;
  limitations: readonly string[];
  evidenceHref?: string;
}) {
  const items = [...new Set(limitations.filter((line) => line.trim()))];
  if (!items.length) return null;
  return (
    <LocalTrace trace={localTrace(subject, { limitations: items })} evidenceHref={evidenceHref}>
      {`${String(items.length)} ${items.length === 1 ? "limitation" : "limitations"}`}
    </LocalTrace>
  );
}

/** Concise inline scope or limitation note placed beside affected judgements (OD-03). */
export function InlineLimitation(props: {
  tone?: "scope" | "warning";
  label?: string;
  ariaLabel?: string;
  role?: "status" | "note";
  children: ReactNode;
}) {
  const Icon = props.tone === "warning" ? AlertTriangle : InfoCircle;
  const labelClass =
    props.tone === "warning" ? "text-[var(--color-warning-text)]" : "text-[var(--cs-ink)]";
  return (
    <aside
      role={props.role}
      aria-label={props.ariaLabel ?? props.label ?? "Scope limitation"}
      className={`cs-limitation${props.tone === "warning" ? " is-warning" : ""}`}
    >
      <Icon
        aria-hidden
        className="cs-limitation-icon mt-0.5 size-4 shrink-0 text-[var(--cs-ink-secondary)]"
      />
      <div className="min-w-0 flex-1">
        {props.label && <strong className={`font-semibold ${labelClass}`}>{props.label}: </strong>}
        <span>{props.children}</span>
      </div>
    </aside>
  );
}

/** Calm, actionable clean-sheet empty state (OD-03). */
export function CleanEmptyState(props: {
  title: string;
  description: string;
  statusRole?: boolean;
  action?: { label: string; href?: string; onPress?: () => void };
  icon?: ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
}) {
  const Icon = props.icon ?? BookOpen01;
  return (
    <section className="cs-empty" aria-label={props.title}>
      <div
        role={props.statusRole ? "status" : undefined}
        className="inline-flex items-center justify-center gap-2"
      >
        <Icon aria-hidden className="size-5 shrink-0 text-[var(--cs-accent)]" />
        <h2 className="cs-heading m-0 text-[18px] leading-[1.3] font-semibold">{props.title}</h2>
      </div>
      <p className="-mt-1.5 m-0 text-sm leading-normal text-[var(--cs-ink-secondary)]">
        {props.description}
      </p>
      {props.action && (
        <footer className="mt-1 flex justify-center">
          {props.action.href !== undefined ? (
            <Button href={props.action.href}>{props.action.label}</Button>
          ) : (
            <Button onPress={props.action.onPress}>{props.action.label}</Button>
          )}
        </footer>
      )}
    </section>
  );
}

/** Error alert with sibling `aria-live="polite"` outside `role="alert"`, retry lock, and focus return. */
export function CleanErrorState(props: {
  title: string;
  description: string;
  onRetry?: () => void | Promise<void>;
  retryLabel?: string;
  pendingLabel?: string;
  isRetrying?: boolean;
  actions?: ReactNode;
}) {
  const [internalRetrying, setInternalRetrying] = useState(false);
  const inFlight = useRef(false);
  const retryButtonRef = useRef<HTMLButtonElement>(null);
  const alertRef = useRef<HTMLDivElement>(null);
  const wasRetrying = useRef(false);
  const isRetrying = (props.isRetrying ?? false) || internalRetrying;
  const isRetryingRef = useRef(isRetrying);

  useLayoutEffect(() => {
    isRetryingRef.current = isRetrying;
  }, [isRetrying]);

  useEffect(() => {
    if (!isRetrying) inFlight.current = false;
    const active = document.activeElement;
    if (
      wasRetrying.current &&
      !isRetrying &&
      (active === null || active === document.body || alertRef.current?.contains(active))
    )
      retryButtonRef.current?.focus();
    wasRetrying.current = isRetrying;
  }, [isRetrying]);

  const handleRetry = () => {
    if (!props.onRetry || inFlight.current || isRetrying) return;
    inFlight.current = true;
    try {
      const result = props.onRetry();
      if (result && typeof (result as Promise<unknown>).then === "function") {
        setInternalRetrying(true);
        void Promise.resolve(result)
          .catch((error: unknown) => {
            console.error("Retry failed", error);
          })
          .finally(() => {
            inFlight.current = false;
            setInternalRetrying(false);
          });
      } else {
        queueMicrotask(() => {
          if (!isRetryingRef.current) inFlight.current = false;
        });
      }
    } catch (error) {
      inFlight.current = false;
      setInternalRetrying(false);
      throw error;
    }
  };

  return (
    <div className="cs-error">
      <div ref={alertRef} role="alert" className="flex items-start gap-3">
        <AlertCircle
          aria-hidden
          className="mt-0.5 size-5 shrink-0 text-[var(--color-error-mark)]"
        />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <strong className="text-[14.5px] font-semibold">{props.title}</strong>
          <p className="m-0 text-[13.5px] leading-normal">{props.description}</p>
          {(props.onRetry || props.actions) && (
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {props.onRetry && (
                <button
                  ref={retryButtonRef}
                  type="button"
                  onClick={handleRetry}
                  disabled={isRetrying}
                  aria-busy={isRetrying || undefined}
                  className="cs-util-btn"
                >
                  {isRetrying
                    ? (props.pendingLabel ?? "Retrying…")
                    : (props.retryLabel ?? "Try again")}
                </button>
              )}
              {props.actions}
            </div>
          )}
        </div>
      </div>
      <p className="m-0 pl-8 text-[13px] font-medium empty:hidden" aria-live="polite">
        {isRetrying ? (props.pendingLabel ?? "Retrying…") : ""}
      </p>
    </div>
  );
}
