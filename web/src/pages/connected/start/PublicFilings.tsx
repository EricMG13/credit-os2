import { useEffect, useId, useRef } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Segmented } from "@/components/kit/Segmented";
import { cx } from "@/utils/cx";
import { field } from "../layout";
import type { PublicDocument, PublicFiling } from "../api";
import {
  documentKey,
  filedAfter,
  filingKey,
  filingWords,
  shownRows,
  type FilingFilter,
  type Outcome,
  type PublicFilingsView,
} from "./publicFilingsModel";

const PUBLIC_TITLE = "SEC filings";
const PUBLIC_EXPLANATION =
  "Add an issuer's SEC filings without downloading them yourself. They are stored with your documents and read the same way. Nothing filed after the as-of date is offered, and nothing here starts a run.";
const NEEDS_AS_OF = "Set the as-of date first: filings filed after it are not offered.";
/** The filters of the filings list, in the order they are drawn. */
const FILTERS: Readonly<Record<FilingFilter, string>> = {
  suggested: "Suggested",
  debt: "May hold debt documents",
  all: "All filings",
};

/** At least 32 px tall everywhere, 44 px at phone width. */
const TARGET = "min-h-8 max-[480px]:min-h-11";
const CHECK = "flex min-w-0 items-start gap-2 text-small text-text-primary";
const BOX = "mt-0.5 size-4 shrink-0";
const ALERT =
  "rounded-ds-sm border border-error-edge bg-error-fill px-3 py-2 text-small wrap-anywhere text-error-text";
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** What became of a document: added (while the draft still holds it), or why it was not. */
function OutcomeLine({ outcome, view }: { outcome?: Outcome; view: PublicFilingsView }) {
  if (!outcome) return null;
  if (!("name" in outcome))
    return <span className="text-caption wrap-anywhere text-error-text">{outcome.problem}</span>;
  if (!view.held.some((file) => file.name === outcome.name)) return null;
  return <span className="text-caption text-success-text">{`Added as ${outcome.name}`}</span>;
}

/** A document's words for its checkbox: its type, its name and what the badges beside it say. */
const documentWords = (doc: PublicDocument) =>
  [
    `${doc.type} · ${doc.document}`,
    doc.debt ? "Agreement exhibit" : "",
    doc.release ? "Earnings release" : "",
  ]
    .filter(Boolean)
    .join(" · ");

const addsWords = (row: PublicFiling) =>
  row.release
    ? "Adds its earnings release (EX-99.1)"
    : row.document
      ? `Adds ${row.document}`
      : "Choose its documents to add";

function FilingDocuments({
  row,
  view,
  id,
}: {
  row: PublicFiling;
  view: PublicFilingsView;
  id: string;
}) {
  const held = view.documents[row.accession];
  if (!held || !view.expanded.has(row.accession)) return null;
  if (held.state === "loading")
    return (
      <p id={id} className="pl-6 text-caption text-text-secondary">
        Listing the documents…
      </p>
    );
  if (held.state === "failed")
    return (
      <p id={id} className="pl-6 text-caption wrap-anywhere text-error-text">
        {held.problem}
      </p>
    );
  return (
    <ul
      id={id}
      aria-label={`Documents of ${filingWords(row)}`}
      className="ml-6 grid gap-1.5 border-l border-border-hairline pl-3"
    >
      {held.listing.documents.map((doc) => {
        const key = documentKey(row.accession, doc.document);
        return (
          <li key={doc.document} className="grid gap-0.5">
            <label className={CHECK}>
              <input
                type="checkbox"
                className={BOX}
                aria-label={documentWords(doc)}
                checked={view.selected.has(key)}
                disabled={view.busy || view.working !== ""}
                onChange={(event) => {
                  view.toggle(key, event.target.checked);
                }}
              />
              <span className="grid min-w-0 gap-0.5">
                <span className="wrap-anywhere">{`${doc.type} · ${doc.document}`}</span>
                {doc.description && doc.description !== doc.type && (
                  <span className="text-caption wrap-anywhere text-text-secondary">
                    {doc.description}
                  </span>
                )}
              </span>
              {doc.debt && (
                <Badge size="sm" color="gray">
                  Agreement exhibit
                </Badge>
              )}
              {doc.release && (
                <Badge size="sm" color="gray">
                  Earnings release
                </Badge>
              )}
            </label>
            <OutcomeLine outcome={view.outcomes[key]} view={view} />
          </li>
        );
      })}
    </ul>
  );
}

function FilingRow({ row, view }: { row: PublicFiling; view: PublicFilingsView }) {
  const documentsId = useId();
  const key = filingKey(row.accession);
  const held = view.documents[row.accession];
  const open = view.expanded.has(row.accession);
  // An expanded filing says each document's outcome in its own list.
  const primary =
    row.release || open ? undefined : view.outcomes[documentKey(row.accession, row.document)];
  const releases =
    row.release && !open && held?.state === "loaded"
      ? held.listing.documents.filter((doc) => doc.release)
      : [];
  const words = filingWords(row);
  return (
    <li className="grid gap-1.5 py-2.5">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
        <label className={CHECK}>
          <input
            type="checkbox"
            className={BOX}
            aria-label={`${words} · ${addsWords(row)}`}
            checked={view.selected.has(key)}
            disabled={view.busy || view.working !== "" || (!row.release && !row.document)}
            onChange={(event) => {
              view.toggle(key, event.target.checked);
            }}
          />
          <span className="grid min-w-0 gap-0.5">
            <span className="font-medium wrap-anywhere">{words}</span>
            <span className="text-caption wrap-anywhere text-text-secondary">{addsWords(row)}</span>
          </span>
        </label>
        <div className="flex flex-wrap items-center gap-2">
          {row.agreements && (
            <Badge size="sm" color="gray">
              May hold debt documents
            </Badge>
          )}
          {/* A toggle that stays where it is, so focus stays on it. */}
          <Button
            size="sm"
            color="link-gray"
            className={TARGET}
            aria-expanded={open}
            aria-controls={open ? documentsId : undefined}
            aria-label={`${open ? "Hide" : "Show"} the documents of ${words}`}
            onPress={() => {
              view.toggleDocuments(row.accession);
            }}
          >
            {open ? "Hide documents" : "Show documents"}
          </Button>
        </div>
      </div>
      <div className="pl-6">
        <OutcomeLine outcome={primary} view={view} />
        {releases.map((doc) => (
          <OutcomeLine
            key={doc.document}
            outcome={view.outcomes[documentKey(row.accession, doc.document)]}
            view={view}
          />
        ))}
      </div>
      <FilingDocuments row={row} view={view} id={documentsId} />
    </li>
  );
}

function Registrant({ view }: { view: PublicFilingsView }) {
  const inputId = useId();
  const idle = !view.busy && view.working === "";
  if (view.registrant)
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-small text-text-primary">
          <span className="font-medium">{view.registrant.name || "Issuer"}</span>
          {view.registrant.ticker && ` (${view.registrant.ticker})`}
          <span className="text-text-secondary">{` · CIK ${view.registrant.cik}`}</span>
        </p>
        <Button
          size="sm"
          color="secondary"
          className={TARGET}
          isDisabled={!idle}
          onPress={view.changeRegistrant}
        >
          Change issuer
        </Button>
      </div>
    );
  return (
    <div className="grid gap-2">
      {/* Not a form: the step itself is one, and a form may not hold another. Enter here searches
          instead of sending the step. */}
      <div className="flex flex-wrap items-end gap-2">
        <div className="grid min-w-0 flex-1 gap-1.5">
          <label htmlFor={inputId} className="text-small font-medium text-text-primary">
            Ticker, company name or CIK
          </label>
          <input
            id={inputId}
            className={cx(field, "text-body", TARGET)}
            maxLength={100}
            autoComplete="off"
            placeholder="e.g. CZR"
            value={view.query}
            onChange={(event) => {
              view.changeQuery(event.target.value);
            }}
            onKeyDown={(event) => {
              if (event.key !== "Enter") return;
              event.preventDefault();
              view.search();
            }}
          />
        </div>
        <Button
          color="secondary"
          className={TARGET}
          isDisabled={!idle || !view.query.trim()}
          onPress={view.search}
        >
          Find
        </Button>
      </div>
      {view.matches && view.matches.length > 0 && (
        <ul aria-label="Issuers found" className="divide-y divide-border-hairline">
          {view.matches.map((match) => (
            <li key={match.cik} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span className="text-small wrap-anywhere text-text-primary">
                <span className="font-medium">{match.name || "Issuer"}</span>
                {match.ticker && ` (${match.ticker})`}
                <span className="text-text-secondary">{` · CIK ${match.cik}`}</span>
              </span>
              <Button
                size="sm"
                color="secondary"
                className={TARGET}
                aria-label={`Use ${match.name || match.cik}`}
                isDisabled={!idle}
                onPress={() => {
                  view.choose(match);
                }}
              >
                Use
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Which filings are left out: the oldest, unless older suggested ones are listed all the same. */
function notListed(more: number, keptOlder: number) {
  if (keptOlder === 0) return `The ${String(more)} oldest are not listed.`;
  const left = more === 1 ? "filing is" : "filings are";
  return `${String(more)} ${left} not listed; every suggested filing is, however old.`;
}

function Listing({ view }: { view: PublicFilingsView }) {
  const listing = view.listing;
  // A listing made for another as-of date is not offered: the next one is being made.
  if (!listing || listing.as_of !== view.asOf) return null;
  const rows = shownRows(listing, view.filter, view.selected);
  const count = view.selected.size;
  return (
    <div className="grid gap-2">
      <p className="text-small text-text-secondary">
        {`Filings by the as-of date ${listing.as_of}.`}
        {listing.later > 0 &&
          ` ${String(listing.later)} filed after it ${listing.later === 1 ? "is" : "are"} not offered.`}
        {listing.more > 0 && ` ${notListed(listing.more, listing.kept_older ?? 0)}`}
      </p>
      <Segmented
        label="Filings shown"
        current={view.filter}
        onSelect={(key) => {
          view.changeFilter(key as FilingFilter);
        }}
        segments={Object.entries(FILTERS).map(([key, label]) => ({ key, label }))}
      />
      {rows.length > 0 ? (
        <ul aria-label="Filings" className="divide-y divide-border-hairline">
          {rows.map((row) => (
            <FilingRow key={row.accession} row={row} view={view} />
          ))}
        </ul>
      ) : (
        <p className="text-small text-text-secondary">
          {view.filter === "suggested"
            ? "No annual report is filed by the as-of date, so nothing is suggested. Show all filings to choose."
            : "No filing of this kind is filed by the as-of date."}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        {/* Secondary: the step's own action, Continue, stays the page's one primary button. */}
        <Button
          color="secondary"
          className={TARGET}
          isDisabled={view.busy || view.working !== "" || count === 0}
          onPress={view.add}
        >
          {count === 0
            ? "Add selections"
            : count === 1
              ? "Add 1 selection"
              : `Add ${String(count)} selections`}
        </Button>
        <p className="text-small text-text-tertiary">
          Each file is fetched in turn, at most one request a second.
        </p>
      </div>
    </div>
  );
}

/** The fetched files the draft holds that were filed after the as-of date now shown. */
function FiledAfter({ view }: { view: PublicFilingsView }) {
  const later = filedAfter(view.held, view.asOf);
  if (later.length === 0) return null;
  return (
    <p role="alert" className={ALERT}>
      {`Filed after the as-of date ${view.asOf}: ${later
        .map((file) => `${file.name} (filed ${file.filed})`)
        .join(
          "; ",
        )}. Remove ${later.length === 1 ? "it" : "them"} from the documents, or set a later as-of date; the review refuses ${later.length === 1 ? "it" : "them"}.`}
    </p>
  );
}

/**
 * The Documents step's SEC filings: a closed disclosure until the analyst opens it (nothing is
 * asked of the service before), then whether filings can be fetched here, the issuer, its
 * filings by the as-of date with the suggested ones chosen, and one Add for the selection.
 */
export function PublicFilings({ view }: { view: PublicFilingsView }) {
  const titleId = useId();
  const status = useRef<HTMLParagraphElement>(null);
  const available = view.status?.available === true;
  // After an Add, focus goes to what it did, so it is read out and never falls to the page.
  useEffect(() => {
    if (view.result) status.current?.focus();
  }, [view.result]);
  return (
    <section aria-labelledby={titleId} className="grid gap-2 sm:col-span-2">
      <div className="grid gap-1">
        <h3 id={titleId} className="text-h4 font-medium">
          {PUBLIC_TITLE}
        </h3>
        <p className="reading-copy text-small text-text-secondary">{PUBLIC_EXPLANATION}</p>
      </div>
      <FiledAfter view={view} />
      {!view.open ? (
        <div>
          <Button
            color="secondary"
            className={TARGET}
            isDisabled={view.busy}
            onPress={view.openPanel}
          >
            Add filings from the SEC
          </Button>
        </div>
      ) : !view.status ? (
        <p className="text-small text-text-secondary">Checking whether filings can be fetched…</p>
      ) : !available ? (
        <p className="text-small wrap-anywhere text-text-secondary">{view.status.message}</p>
      ) : (
        <div className="grid gap-3 rounded-ds-md border border-border-hairline px-4 py-3">
          <p className="text-caption text-text-tertiary">{view.status.message}</p>
          <Registrant view={view} />
          {view.registrant && !DATE.test(view.asOf) && (
            <p className="text-small text-text-secondary">{NEEDS_AS_OF}</p>
          )}
          <Listing view={view} />
          <p
            ref={status}
            role="status"
            tabIndex={-1}
            className="text-small text-text-secondary outline-none empty:hidden"
          >
            {view.progress
              ? `Fetching ${String(Math.min(view.progress.done + 1, view.progress.total))} of ${String(view.progress.total)}…`
              : view.working || view.result}
          </p>
          {view.problem && (
            <p role="alert" className={ALERT}>
              {view.problem}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
