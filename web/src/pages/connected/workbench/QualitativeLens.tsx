import { useId, useState, type ReactNode } from "react";
import { Alert } from "@/components/alert/Alert";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { IssuerNameLink } from "../IssuerNameLink";
import { plainText } from "../richText";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { buildQualitativeView, matchSpans, MAX_SEARCH } from "./qualitativeModel";
import type { QueryPayload } from "./workbenchTypes";

const FOCUS =
  "min-h-8 min-w-8 outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
const INPUT = `flex-1 min-w-64 rounded-ds-sm border border-border-control bg-surface-card px-3 text-small text-text-primary placeholder:text-text-small-strong ${FOCUS}`;
const WRAP = "align-top wrap-anywhere whitespace-normal py-2";
const TH_WRAP = "align-top min-w-36 break-words whitespace-normal py-2";
const PASSAGE_CAP = 5;
const ISSUER_PAGE_SIZE = 10;
const TIMELINE_PAGE_SIZE = 20;
const CARD = "cs-cov-card col-span-12 grid min-w-0 gap-4";
const HDR = "flex flex-wrap items-center justify-between gap-2";
const H2 = "text-base font-semibold text-text-primary";
const MUTED = "text-small text-text-small-strong";
const MARK = "rounded-ds-xs bg-action-subtle-hover px-0.5 text-text-primary";
const TERT = { size: "sm" as const, color: "tertiary" as const, className: FOCUS };
const Dash = () => <span className="text-text-small-strong">–</span>;

function Highlight({ text, terms }: { text: string; terms: readonly string[] }) {
  const spans = matchSpans(text, terms);
  if (!spans.length) return <>{text}</>;
  const out: ReactNode[] = [];
  let at = 0;
  for (const [s, e] of spans) {
    if (s > at) out.push(text.slice(at, s));
    out.push(
      <mark key={s} className={MARK}>
        {text.slice(s, e)}
      </mark>,
    );
    at = e;
  }
  if (at < text.length) out.push(text.slice(at));
  return <>{out}</>;
}

function PaginationBar({
  label,
  page,
  totalPages,
  start,
  end,
  total,
  onPageChange,
}: {
  label: string;
  page: number;
  totalPages: number;
  start: number;
  end: number;
  total: number;
  onPageChange: (nextPage: number) => void;
}) {
  if (totalPages <= 1) return null;
  return (
    <nav
      aria-label={`${label} pagination`}
      className="flex flex-wrap items-center justify-between gap-2 border-t border-border-hairline pt-3 text-small"
    >
      <p aria-live="polite" className={`${MUTED} tabular-nums`}>
        {`Page ${String(page)} of ${String(totalPages)} · ${String(start + 1)}–${String(end)} of ${String(total)}`}
      </p>
      <div className="flex items-center gap-2">
        <Button
          size="sm"
          color="secondary"
          className={FOCUS}
          isDisabled={page <= 1}
          aria-label={`Previous page of ${label}`}
          onPress={() => {
            onPageChange(Math.max(1, page - 1));
          }}
        >
          Previous
        </Button>
        <Button
          size="sm"
          color="secondary"
          className={FOCUS}
          isDisabled={page >= totalPages}
          aria-label={`Next page of ${label}`}
          onPress={() => {
            onPageChange(Math.min(totalPages, page + 1));
          }}
        >
          Next
        </Button>
      </div>
    </nav>
  );
}

type Props = {
  data: QueryPayload;
  showRec: boolean;
  selectedIssuer?: string | null;
  onIssuer: (key: string, event: { target: Element }) => void;
  onTrace: (traceId: string, event: { target: Element }) => void;
};

export function QualitativeLens({ data, showRec, selectedIssuer, onIssuer, onTrace }: Props) {
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const searchId = useId();
  const { terms, shown, status, items, disclosures, milestoneCount } = buildQualitativeView(
    data,
    search,
    showRec,
  );
  const externalKey = [showRec ? "1" : "0", data.rows.map((r) => r.key).join("\0")].join("\u0001");
  const [prevExternal, setPrevExternal] = useState(externalKey);
  const [gridPage, setGridPage] = useState(1);
  const [timelinePage, setTimelinePage] = useState(1);
  if (prevExternal !== externalKey) {
    setPrevExternal(externalKey);
    setGridPage(1);
    setTimelinePage(1);
  }
  const updateSearch = (next: string) => {
    setSearch(next);
    setGridPage(1);
    setTimelinePage(1);
  };

  const gridTotalPages = Math.max(1, Math.ceil(shown.length / ISSUER_PAGE_SIZE));
  const currentGridPage = Math.min(gridPage, gridTotalPages);
  const gridStart = (currentGridPage - 1) * ISSUER_PAGE_SIZE;
  const gridEnd = Math.min(shown.length, gridStart + ISSUER_PAGE_SIZE);
  const pagedShown = shown.slice(gridStart, gridEnd);

  const tlTotalPages = Math.max(1, Math.ceil(items.length / TIMELINE_PAGE_SIZE));
  const currentTlPage = Math.min(timelinePage, tlTotalPages);
  const tlStart = (currentTlPage - 1) * TIMELINE_PAGE_SIZE;
  const tlEnd = Math.min(items.length, tlStart + TIMELINE_PAGE_SIZE);
  const pagedItems = items.slice(tlStart, tlEnd);

  const gridRegion = scrollRegion(true, "Qualitative research grid");

  return (
    <div className="grid min-w-0 grid-cols-12 gap-4">
      <section className={CARD} aria-label="Research passages">
        <div className={HDR}>
          <h2 className={H2}>Research passages</h2>
          <p role="status" aria-live="polite" className={`${MUTED} tabular-nums`}>
            {status}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor={searchId} className="text-small font-medium text-text-primary">
            Search passages
          </label>
          <input
            id={searchId}
            type="search"
            maxLength={MAX_SEARCH}
            value={search}
            onChange={(e) => {
              updateSearch(e.target.value);
            }}
            placeholder="e.g. liquidity, covenant"
            autoComplete="off"
            className={INPUT}
          />
          {search.length > 0 && (
            <Button {...TERT} onPress={updateSearch.bind(null, "")}>
              Clear search
            </Button>
          )}
        </div>
        {terms.length > 0 && shown.length === 0 ? (
          <p
            className={`rounded-ds-sm border border-border-hairline bg-surface-subtle p-4 ${MUTED}`}
          >
            No qualitative passages match the current search.
          </p>
        ) : (
          <div className="cs-cov-table-wrap" {...gridRegion}>
            <table className="cs-cov-table" aria-label="Research passages table">
              <thead>
                <tr>
                  {["Issuer", "Posture & Clearance", "Passages", "Trace"].map((c) => (
                    <th key={c} scope="col">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {pagedShown.map(({ entry: e }) => {
                  const isSearching = terms.length > 0;
                  const isExpanded = Boolean(expanded[e.key]);
                  const plainPassages = e.passages.map((p) => plainText(p));
                  const matchingPassages = isSearching
                    ? plainPassages.filter((p) => matchSpans(p, terms).length > 0)
                    : [];
                  const useMatches = isSearching && matchingPassages.length > 0;
                  const visiblePassages = useMatches
                    ? matchingPassages
                    : isExpanded
                      ? plainPassages
                      : plainPassages.slice(0, PASSAGE_CAP);
                  const showToggle = !useMatches && plainPassages.length > PASSAGE_CAP;
                  return (
                    <tr
                      key={e.key}
                      className={e.key === selectedIssuer ? "bg-surface-selected" : undefined}
                      aria-current={e.key === selectedIssuer || undefined}
                    >
                      <th scope="row" className={TH_WRAP}>
                        <span className="inline-flex flex-wrap items-center gap-1">
                          <IssuerNameLink name={e.name} folder={e.runFolder}>
                            <Highlight text={e.name} terms={terms} />
                          </IssuerNameLink>
                          <IssuerDetailsButton
                            name={e.name}
                            onOpen={(ev) => {
                              onIssuer(e.key, { target: ev.currentTarget });
                            }}
                          />
                        </span>
                        {e.meta && (
                          <div className="text-caption text-text-small-strong">
                            <Highlight text={e.meta} terms={terms} />
                          </div>
                        )}
                        {e.unverified && (
                          <Badge size="sm" color="warning" className="mt-1">
                            <Highlight text="Unverified" terms={terms} />
                          </Badge>
                        )}
                      </th>
                      <td className={WRAP}>
                        {e.tags.length ? (
                          e.tags.map(([l, v]) => (
                            <p key={l} className="mt-1 first:mt-0">
                              <span className="font-medium">{l}: </span>
                              <Highlight text={v} terms={terms} />
                            </p>
                          ))
                        ) : (
                          <Dash />
                        )}
                      </td>
                      <td className={WRAP}>
                        {visiblePassages.length ? (
                          <>
                            {visiblePassages.map((p, i) => (
                              <p key={i} className="mt-2 first:mt-0 text-small text-text-primary">
                                <Highlight text={p} terms={terms} />
                              </p>
                            ))}
                            {showToggle && (
                              <Button
                                {...TERT}
                                className={`${FOCUS} mt-2`}
                                aria-expanded={isExpanded}
                                onPress={() => {
                                  setExpanded((prev) => ({ ...prev, [e.key]: !prev[e.key] }));
                                }}
                              >
                                {isExpanded
                                  ? "Show fewer passages"
                                  : `Show all ${String(plainPassages.length)} passages`}
                              </Button>
                            )}
                          </>
                        ) : (
                          <span className="text-text-small-strong">
                            No qualitative passages supplied
                          </span>
                        )}
                      </td>
                      <td className="align-top">
                        {e.traceId ? (
                          <Button
                            {...TERT}
                            aria-label={`Trace ${e.name}`}
                            onPress={onTrace.bind(null, e.traceId)}
                          >
                            Trace
                          </Button>
                        ) : (
                          <Dash />
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {!(terms.length > 0 && shown.length === 0) && (
          <PaginationBar
            label="Research passages"
            page={currentGridPage}
            totalPages={gridTotalPages}
            start={gridStart}
            end={gridEnd}
            total={shown.length}
            onPageChange={setGridPage}
          />
        )}
      </section>
      <section className={CARD} aria-label="Catalyst and decision timeline">
        <div className={HDR}>
          <h2 className={H2}>Catalyst & decision timeline</h2>
          <span className={`${MUTED} tabular-nums`}>{milestoneCount}</span>
        </div>
        {terms.length > 0 && (
          <p className={MUTED}>Showing the milestones of matching issuers only.</p>
        )}
        {disclosures.length > 0 && (
          <Alert tone="warning" title="Withheld & excluded event disclosure">
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {disclosures.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          </Alert>
        )}
        {items.length ? (
          <>
            <ol start={tlStart + 1} className="divide-y divide-border-hairline text-small">
              {pagedItems.map((item) => (
                <li key={item.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2">
                  <time
                    dateTime={/^\d{4}-\d{2}-\d{2}/.test(item.date) ? item.date : undefined}
                    className="font-medium text-text-primary tabular-nums"
                  >
                    {item.date}
                  </time>
                  <span className="inline-flex flex-wrap items-center gap-1">
                    <IssuerNameLink name={item.issuerName} folder={item.runFolder} />
                    <IssuerDetailsButton
                      name={item.issuerName}
                      onOpen={(ev) => {
                        onIssuer(item.issuerKey, { target: ev.currentTarget });
                      }}
                    />
                  </span>
                  <Badge size="sm" color="gray">
                    {item.category}
                  </Badge>
                  <span className="text-text-primary">
                    <Highlight text={item.summary} terms={terms} />
                  </span>
                </li>
              ))}
            </ol>
            <PaginationBar
              label="Catalyst and decision timeline"
              page={currentTlPage}
              totalPages={tlTotalPages}
              start={tlStart}
              end={tlEnd}
              total={items.length}
              onPageChange={setTimelinePage}
            />
          </>
        ) : (
          <p className={MUTED}>No dated catalysts or decision milestones in active scope.</p>
        )}
      </section>
    </div>
  );
}
