import { useCallback, useDeferredValue, useMemo, useRef, useState } from "react";
import { SearchLg } from "@untitledui/icons";
import { styles } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { cx } from "@/utils/cx";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { useResource } from "../useResource";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { LibraryFilterBar } from "./LibraryFilterBar";
import {
  evidenceQuery,
  matchesEvidenceDoc,
  type EvidenceFilters,
  type EvidenceReply,
} from "./adapter";

const NO_FILTERS = { query: "", issuer: null, documentType: null, source: null };
const EVIDENCE_FIELDS = [
  { field: "issuer", label: "Issuer" },
  { field: "documentType", label: "Document type" },
  { field: "source", label: "Source" },
] as const;
const SEARCH = {
  label: "Search evidence documents",
  placeholder: "Search filenames, issuers, types, sources",
  maxLength: 200,
};
const HEADINGS = ["Date", "Document name", "Issuer", "Document type", "Run as of", "Source"];
const DOCUMENT_TYPE_LABELS: Record<string, string> = {
  "htm.jsonl": "HTML (extracted)",
  "html.jsonl": "HTML (extracted)",
};
const RAW_EXTRACTED_SUFFIX = /(?:\.html?)?\.jsonl$/i;
const displayDocumentName = (raw: string) => {
  const cleaned = raw.trim().replace(RAW_EXTRACTED_SUFFIX, "");
  return cleaned || raw;
};
const documentTypeLabel = (raw: string) => DOCUMENT_TYPE_LABELS[raw.trim().toLowerCase()] ?? raw;

const documentLinkClass = cx(
  styles.common.root,
  styles.colors["link-gray"].root,
  styles.sizes.sm.linkRoot,
  "min-h-8 text-left text-small font-semibold whitespace-normal wrap-anywhere *:data-text:decoration-current",
);

async function loadEvidence(signal: AbortSignal, query = ""): Promise<EvidenceReply> {
  const response = await fetch(`/connected/library/evidence${query}`, {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<EvidenceReply>;
}

type Results = { reply: EvidenceReply; filters: EvidenceFilters; onClear: () => void };

function EvidenceResults({ reply, filters, onClear }: Results) {
  const { query, issuer, documentType, source } = filters;
  const deferredQuery = useDeferredValue(query);
  const { documents } = reply;
  const docs = useMemo(
    () =>
      documents.filter((doc) =>
        matchesEvidenceDoc(doc, { query: deferredQuery, issuer, documentType, source }),
      ),
    [documents, deferredQuery, issuer, documentType, source],
  );
  const status = `Showing ${String(docs.length)} of ${String(reply.totalCount)} document${reply.totalCount === 1 ? "" : "s"}`;
  return (
    <>
      <p role="status" className="m-0 text-small text-text-small-strong tabular-nums">
        {status}
      </p>
      {docs.length === 0 ? (
        <CleanEmptyState
          title="No documents match these filters."
          description="Clear filters to see all documents."
          statusRole
          icon={SearchLg}
          action={{ label: "Show all documents", onPress: onClear }}
        />
      ) : (
        <div
          className="cs-cov-table-wrap rounded-ds-md border border-border-hairline [&_td]:text-left! [&_th]:text-left! [&>div]:overflow-visible"
          {...scrollRegion(true, "Evidence hub table")}
        >
          <div className="relative overflow-x-auto">
            <table className="w-full border-collapse text-body">
              <caption className="sr-only">Evidence hub</caption>
              <thead>
                <tr className="border-b-2 border-border-hairline">
                  {HEADINGS.map((heading, index) => (
                    <th
                      key={heading}
                      scope="col"
                      className={`px-3 py-2 text-caption font-medium whitespace-nowrap text-text-small-strong ${index === 0 ? "sticky left-0 bg-surface-card text-left" : "text-left"}`}
                    >
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr
                    key={`${doc.runFolder}:${doc.documentName}:${doc.source}`}
                    className="group/trace relative border-b border-border-hairline"
                  >
                    <th
                      scope="row"
                      className="sticky left-0 bg-surface-card px-3 py-2 text-left font-medium whitespace-nowrap tabular-nums"
                    >
                      {doc.date ?? "–"}
                    </th>
                    <td className="px-3 py-2 text-left">
                      <a
                        className={documentLinkClass}
                        href={doc.evidenceUrl}
                        aria-label={doc.documentName}
                        title={doc.documentName}
                      >
                        <span data-text className="min-w-0">
                          {displayDocumentName(doc.documentName)}
                        </span>
                      </a>
                    </td>
                    <td className="px-3 py-2 text-left whitespace-nowrap">{doc.issuerName}</td>
                    <td className="px-3 py-2 text-left font-mono text-caption whitespace-nowrap text-text-small-strong">
                      {documentTypeLabel(doc.documentType)}
                    </td>
                    <td className="px-3 py-2 text-left whitespace-nowrap tabular-nums">
                      {doc.runAsOf ?? "–"}
                    </td>
                    <td className="px-3 py-2 text-left whitespace-nowrap">{doc.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

/** Cross-issuer Evidence Hub (strict Evidence surface: stored filenames & run Evidence links). */
export function EvidenceHubTab() {
  const [filters, setFilters] = useState<EvidenceFilters>(NO_FILTERS);
  const searchRef = useRef<HTMLInputElement>(null);
  const filterQuery = evidenceQuery(filters);
  const initial = useResource(loadEvidence);
  const base = initial.value;
  const query = base && base.totalCount > base.documents.length ? filterQuery : "";
  const loadFiltered = useCallback(
    (signal: AbortSignal) => (query ? loadEvidence(signal, query) : Promise.resolve(undefined)),
    [query],
  );
  const filtered = useResource(loadFiltered);
  const { value: reply, error, retry } = query ? filtered : initial;
  const clear = () => {
    setFilters(NO_FILTERS);
    searchRef.current?.focus();
  };
  const content = error ? (
    <CleanErrorState
      title="Evidence documents could not be loaded"
      description="Try again or ask the administrator."
      onRetry={retry}
    />
  ) : reply ? (
    <EvidenceResults reply={reply} filters={filters} onClear={clear} />
  ) : (
    <Skeleton lines={3} />
  );
  if (!base) return content;
  if (base.totalCount === 0)
    return (
      <>
        <p role="status" className="m-0 text-small text-text-small-strong tabular-nums">
          Showing 0 of 0 documents
        </p>
        <CleanEmptyState
          title="No source documents recorded"
          description="Documents appear after runs publish."
        />
      </>
    );
  const { facets: f, documents: docs } = base;
  const labels = new Map(
    (f?.issuers?.length ? f.issuers : docs).map((i) => [i.issuerKey, i.issuerName]),
  );
  const rawTypes = f?.documentTypes ?? [...new Set(docs.map((d) => d.documentType))];
  const choices = {
    issuer: Array.from(labels, ([value, label]) => ({ value, label })),
    documentType: rawTypes.map((value) => ({ value, label: documentTypeLabel(value) })),
    source: f?.sources ?? [...new Set(docs.map((d) => d.source))],
  };
  return (
    <div className="grid min-w-0 gap-3" data-report-tab="evidence">
      <LibraryFilterBar
        choices={choices}
        fields={EVIDENCE_FIELDS}
        filters={filters}
        search={SEARCH}
        searchRef={searchRef}
        onChange={(change) => {
          setFilters((previous) => ({ ...previous, ...change }));
        }}
        onClear={filterQuery ? clear : undefined}
      />
      {content}
    </div>
  );
}
