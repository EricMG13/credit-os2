// Create-briefing form for Pulse Discovery and Focused Research, with public-search warning.
import { useId, useState, type SubmitEvent } from "react";
import { Globe01 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { SelectMenu, type SelectMenuOption } from "@/components/base/select/select-menu";
import { Segmented } from "@/components/kit/Segmented";
import { cx } from "@/utils/cx";
import {
  createBriefing,
  useBriefingErrorText,
  type BriefingMode,
  type BriefingRecord,
  type BriefingScopeKind,
  type BriefingVisibility,
  type BriefingWindowPreset,
} from "./briefingsApi";
import { SIGNAL_MARKETS, SIGNAL_WINDOWS } from "./FeedControls";
import { FOCUS, TARGET } from "./parts/classes";

export const PRIVATE_SCOPES = new Set<BriefingScopeKind>(["private_watchlist", "private_fund"]);
export const PUBLIC_SCOPES = new Set<BriefingScopeKind>(["desk_all", "market", "public_issuer"]);

const SCOPE_OPTIONS: readonly SelectMenuOption<BriefingScopeKind>[] = [
  { value: "desk_all", label: "Desk all" },
  { value: "market", label: "Market" },
  { value: "public_issuer", label: "Public issuer" },
  { value: "private_watchlist", label: "Private watchlist" },
  { value: "shared_watchlist", label: "Shared watchlist" },
  { value: "shared_portfolio", label: "Shared portfolio" },
  { value: "private_fund", label: "Private fund" },
];

const WINDOW_PRESETS: readonly BriefingWindowPreset[] = [...SIGNAL_WINDOWS, "custom"];

const PUBLIC_SEARCH_WARNING =
  "Public web search sends only the public fields above (issuer, market tags, topic phrase, dates) to the external search provider. Never type private project code names, MNPI, or confidential client details.";

export function scopeLabel(kind: BriefingScopeKind): string {
  return SCOPE_OPTIONS.find((opt) => opt.value === kind)?.label ?? kind;
}

export function BriefingComposer({
  mode,
  onMode,
  onCreated,
}: {
  mode: BriefingMode;
  onMode: (mode: BriefingMode) => void;
  onCreated: (created: BriefingRecord) => void;
}) {
  const briefingErrorText = useBriefingErrorText();
  const webCheckId = useId();
  const fromDateId = useId();
  const toDateId = useId();
  const marketSelectId = useId();

  const [name, setName] = useState("");
  const [scopeKind, setScopeKind] = useState<BriefingScopeKind>("desk_all");
  const [scopeRef, setScopeRef] = useState("");
  const [windowPreset, setWindowPreset] = useState<BriefingWindowPreset>("1M");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [topicQuery, setTopicQuery] = useState("");
  const [markets, setMarkets] = useState<string[]>([]);
  const [visibility, setVisibility] = useState<BriefingVisibility>("private");
  const [allowWebSearch, setAllowWebSearch] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const privateOnly = PRIVATE_SCOPES.has(scopeKind);
  const effectiveVisibility: BriefingVisibility = privateOnly ? "private" : visibility;

  const handleScopeChange = (next: BriefingScopeKind) => {
    setScopeKind(next);
    if (next === "desk_all") setScopeRef("");
    else if (next === "market") {
      setScopeRef(SIGNAL_MARKETS[0]);
      setMarkets([]);
    } else if (scopeKind === "market" || scopeKind === "desk_all") setScopeRef("");
    if (PRIVATE_SCOPES.has(next)) setVisibility("private");
  };

  const toggleMarket = (market: string) => {
    setMarkets((prev) =>
      prev.includes(market) ? prev.filter((item) => item !== market) : [...prev, market],
    );
  };

  const handleSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!name.trim() || submitting) return;
    if (windowPreset === "custom" && dateFrom && dateTo && dateFrom > dateTo) {
      setError("From date must not be after To date.");
      return;
    }
    setError(null);
    setSubmitting(true);
    void createBriefing({
      name: name.trim(),
      mode,
      visibility: effectiveVisibility,
      scope_kind: scopeKind,
      scope_ref: scopeKind === "desk_all" ? "" : scopeRef.trim(),
      window_preset: windowPreset,
      ...(windowPreset === "custom" ? { date_from: dateFrom, date_to: dateTo } : {}),
      topic_query: mode === "focused" ? topicQuery.trim() : "",
      markets: scopeKind === "market" ? [] : markets,
      allow_web_search: allowWebSearch,
    })
      .then((created) => {
        setName("");
        setTopicQuery("");
        setAllowWebSearch(false);
        onCreated(created);
      })
      .catch((failure: unknown) => {
        setError(briefingErrorText(failure));
      })
      .finally(() => {
        setSubmitting(false);
      });
  };

  return (
    <section
      aria-label="Create briefing"
      className="rounded-ds-lg border border-border-subtle bg-surface-card p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-h3 text-text-primary">New briefing</h2>
          <p className="mt-0.5 text-small text-text-secondary">
            {mode === "pulse"
              ? "Pulse Discovery scans material credit events across your chosen scope."
              : "Focused Research synthesizes archive, vendor email, and optional public search on a topic."}
          </p>
        </div>
        <Segmented
          label="Briefing mode in form"
          current={mode}
          onSelect={(value) => {
            onMode(value as BriefingMode);
          }}
          segments={[
            { key: "pulse", label: "Pulse" },
            { key: "focused", label: "Focused Research" },
          ]}
        />
      </div>

      {error ? (
        <div className="mt-4">
          <Alert tone="error" title={error} />
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Input
            label="Briefing name"
            placeholder="EU Leveraged Loans Weekly"
            value={name}
            maxLength={80}
            onChange={setName}
            isRequired
          />
          <SelectMenu
            label="Scope"
            options={SCOPE_OPTIONS}
            value={scopeKind}
            onChange={handleScopeChange}
          />
        </div>

        {scopeKind === "market" ? (
          <div className="flex flex-col gap-1.5">
            <label htmlFor={marketSelectId} className="text-small font-medium text-text-tertiary">
              Market scope
            </label>
            <select
              id={marketSelectId}
              value={scopeRef}
              onChange={(event) => {
                setScopeRef(event.target.value);
              }}
              className={`min-h-9 rounded-ds-sm border border-border-control bg-surface-card px-3 text-small text-text-primary ${FOCUS}`}
            >
              {SIGNAL_MARKETS.map((mkt) => (
                <option key={mkt} value={mkt}>
                  {mkt}
                </option>
              ))}
            </select>
          </div>
        ) : scopeKind !== "desk_all" ? (
          <Input
            label="Scope reference"
            placeholder="Issuer, watchlist, portfolio, or fund identifier"
            value={scopeRef}
            maxLength={200}
            onChange={setScopeRef}
            isRequired
          />
        ) : null}

        <div className="flex flex-col gap-2">
          <span className="text-small font-medium text-text-tertiary">Horizon</span>
          <Segmented
            label="Window preset"
            current={windowPreset}
            onSelect={(value) => {
              setWindowPreset(value as BriefingWindowPreset);
            }}
            segments={WINDOW_PRESETS.map((preset) => ({
              key: preset,
              label: preset === "custom" ? "Custom" : preset,
            }))}
          />
          {windowPreset === "custom" ? (
            <div className="mt-1 flex flex-wrap items-end gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor={fromDateId} className="text-caption text-text-tertiary">
                  From date
                </label>
                <input
                  id={fromDateId}
                  type="date"
                  value={dateFrom}
                  onChange={(event) => {
                    setDateFrom(event.target.value);
                  }}
                  required
                  className={`min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-small text-text-primary ${FOCUS}`}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor={toDateId} className="text-caption text-text-tertiary">
                  To date
                </label>
                <input
                  id={toDateId}
                  type="date"
                  value={dateTo}
                  onChange={(event) => {
                    setDateTo(event.target.value);
                  }}
                  required
                  className={`min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-small text-text-primary ${FOCUS}`}
                />
              </div>
            </div>
          ) : null}
        </div>

        {mode === "focused" ? (
          <Input
            label="Topic query (max 120 chars)"
            placeholder="Refinancing walls, LME, or covenant triggers"
            value={topicQuery}
            maxLength={120}
            onChange={setTopicQuery}
            hint={`${String(topicQuery.length)} / 120`}
          />
        ) : null}

        {scopeKind !== "market" ? (
          <div className="flex flex-col gap-1.5">
            <span className="text-small font-medium text-text-tertiary">Markets (optional)</span>
            <div role="group" aria-label="Briefing markets" className="flex flex-wrap gap-1.5">
              {SIGNAL_MARKETS.map((market) => {
                const selected = markets.includes(market);
                return (
                  <button
                    key={market}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => {
                      toggleMarket(market);
                    }}
                    className={cx(
                      "cursor-pointer rounded-ds-sm border px-2.5 text-caption font-medium transition duration-100",
                      TARGET,
                      FOCUS,
                      selected
                        ? "border-action bg-surface-selected text-text-link"
                        : "border-border-hairline bg-surface-card text-text-secondary hover:bg-surface-subtle hover:text-text-primary",
                    )}
                  >
                    {market}
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <span className="text-small font-medium text-text-tertiary">Visibility</span>
          <div role="group" aria-label="Briefing visibility" className="flex items-center gap-2">
            {(["private", "shared"] as const).map((vis) => {
              const disabled = vis === "shared" && privateOnly;
              const active = effectiveVisibility === vis;
              return (
                <button
                  key={vis}
                  type="button"
                  disabled={disabled}
                  aria-pressed={active}
                  onClick={() => {
                    setVisibility(vis);
                  }}
                  className={cx(
                    "rounded-ds-sm border px-3 text-small font-medium capitalize",
                    TARGET,
                    FOCUS,
                    disabled && "cursor-not-allowed opacity-50",
                    !disabled && "cursor-pointer",
                    active
                      ? "border-action bg-surface-selected text-text-link"
                      : "border-border-hairline bg-surface-card text-text-secondary",
                  )}
                >
                  {vis}
                </button>
              );
            })}
          </div>
          {privateOnly ? (
            <span className="text-caption text-text-tertiary">
              Private watchlists and private funds cannot be shared.
            </span>
          ) : null}
        </div>

        <div className="flex flex-col gap-2 rounded-ds-sm border border-warning-edge bg-warning-fill p-3 sm:flex-row sm:items-start sm:gap-3">
          <label
            htmlFor={webCheckId}
            className="flex shrink-0 cursor-pointer items-center gap-2 text-small font-medium text-text-primary"
          >
            <input
              id={webCheckId}
              type="checkbox"
              checked={allowWebSearch}
              onChange={(event) => {
                setAllowWebSearch(event.target.checked);
              }}
              className="size-4 accent-action"
            />
            <Globe01 className="size-4 text-warning-mark" aria-hidden="true" />
            <span>Include public web search</span>
          </label>
          <p className="text-small text-warning-text">{PUBLIC_SEARCH_WARNING}</p>
        </div>

        <div className="flex items-center justify-end">
          <Button type="submit" color="primary" size="md" isDisabled={submitting || !name.trim()}>
            {submitting ? "Creating..." : "Create briefing"}
          </Button>
        </div>
      </form>
    </section>
  );
}
