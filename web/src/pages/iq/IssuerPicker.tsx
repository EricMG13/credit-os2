import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { searchIssuers, type Failure } from "./api";
import { isFailure, isPageMissingFailure } from "./refusals";

export type PickerIssuer = { key: string; name: string; asOf?: string | null };

type TriggerMatch = { query: string; start: number; end: number };
type LookupState = { query: string; issuers: readonly PickerIssuer[]; error: string | null };

const TRIGGER_RE = /(?:^|\s)(@([^\s]*))$/;
const CHIP_CLS =
  "inline-flex items-center gap-1.5 rounded-full border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-2 py-0.5 text-small text-[var(--cs-ink)]";
const OPTION_CLS =
  "flex w-full items-center justify-between gap-3 rounded-[var(--cs-radius-control)] px-2.5 " +
  "py-1.5 text-left text-small hover:bg-[var(--cs-surface-muted)] disabled:opacity-50";

function activeTrigger(text: string): TriggerMatch | null {
  const match = TRIGGER_RE.exec(text);
  if (!match) return null;
  const token = match[1];
  const query = match[2];
  if (token === undefined || query === undefined) return null;
  const start = match.index + (match[0].length - token.length);
  return { query, start, end: start + token.length };
}

export function IssuerPicker({
  text,
  picked,
  disabled = false,
  onPick,
  onRemove,
  onSessionError,
}: {
  text: string;
  picked: readonly PickerIssuer[];
  disabled?: boolean;
  onPick: (issuer: PickerIssuer, tokenStart: number, tokenEnd: number) => void;
  onRemove: (key: string) => void;
  onSessionError?: (failure: Failure) => void;
}) {
  const trigger = disabled ? null : activeTrigger(text);
  const activeQuery = trigger?.query ?? null;
  const [prevQuery, setPrevQuery] = useState<string | null>(activeQuery);
  const [lookup, setLookup] = useState<LookupState | null>(null);
  const errorCbRef = useRef(onSessionError);

  useEffect(() => {
    errorCbRef.current = onSessionError;
  }, [onSessionError]);

  if (prevQuery !== activeQuery) {
    setPrevQuery(activeQuery);
    setLookup(null);
  }

  useEffect(() => {
    if (activeQuery === null) return;
    let cancelled = false;
    void searchIssuers(activeQuery)
      .then((reply) => {
        if (!cancelled) setLookup({ query: activeQuery, issuers: reply.issuers, error: null });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (isFailure(error) && (error.error === "iq_unavailable" || isPageMissingFailure(error))) {
          if (errorCbRef.current) {
            errorCbRef.current(error);
            return;
          }
        }
        if (!isFailure(error)) console.warn("IQ issuer search failed", error);
        setLookup({
          query: activeQuery,
          issuers: [],
          error: isFailure(error) ? error.message : "Could not load matching options.",
        });
      });
    return () => {
      cancelled = true;
    };
  }, [activeQuery]);

  const current = lookup !== null && lookup.query === activeQuery ? lookup : null;
  if (picked.length === 0 && current === null) return null;
  const pickedKeys = new Set(picked.map((item) => item.key));
  const activeReply =
    trigger !== null && current !== null && current.error === null ? current : null;

  return (
    <div className="flex flex-col gap-2">
      {picked.length > 0 && (
        <ul aria-label="Selected topics" className="flex flex-wrap items-center gap-2">
          {picked.map((item) => (
            <li key={item.key} className={CHIP_CLS}>
              <Badge size="sm" color="gray">
                {item.name}
              </Badge>
              <button
                type="button"
                disabled={disabled}
                aria-label={`Remove ${item.name}`}
                onClick={() => {
                  onRemove(item.key);
                }}
                className="inline-flex size-8 shrink-0 items-center justify-center rounded-[var(--cs-radius-chip)] text-small text-text-small-strong hover:bg-[var(--cs-surface-muted)] disabled:text-text-disabled"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      {current !== null && current.error !== null && (
        <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
          <p className="text-small text-[var(--color-error-text)]">{current.error}</p>
        </div>
      )}
      {activeReply !== null && activeReply.issuers.length === 0 && (
        <p role="status" className="text-small text-text-small-strong">
          No matching options
        </p>
      )}
      {trigger !== null && activeReply !== null && activeReply.issuers.length > 0 && (
        <div
          role="listbox"
          aria-label="Matching companies"
          className="cs-ops-card flex flex-col gap-1 p-2 shadow-none"
        >
          {activeReply.issuers.map((item) => (
            <button
              key={item.key}
              type="button"
              role="option"
              aria-selected={pickedKeys.has(item.key)}
              onClick={() => {
                onPick(item, trigger.start, trigger.end);
              }}
              className={OPTION_CLS}
            >
              <span className="font-medium text-[var(--cs-ink)]">{item.name}</span>
              <span className="flex items-center gap-2 text-xs text-text-small-strong">
                <span>{item.key}</span>
                {item.asOf ? <span>{item.asOf}</span> : null}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
