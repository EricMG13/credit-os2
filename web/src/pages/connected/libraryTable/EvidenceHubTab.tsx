import { useCallback, useRef, useState } from "react";
import { SearchLg } from "@untitledui/icons";
import { ChartTable } from "@/components/chart/ChartTable";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { useResource } from "../useResource";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { LibraryFilterBar } from "./LibraryFilterBar";
import {
  evidenceQuery,
  matchesEvidenceDoc,
  type EvidenceDocument,
  type EvidenceFilters,
  type EvidenceReply,
} from "./adapter";

const NO_FILTERS = { query: "", issuer: null, documentType: null, source: null };
const EVIDENCE_FIELDS = [
  { field: "issuer", label: "Issuer" },
  { field: "documentType", label: "Document Type" },
  { field: "source", label: "Source" },
] as const;
const SEARCH = {
  label: "Search evidence documents",
  placeholder: "Search filenames, issuers, types, sources",
  maxLength: 200,
};
const HEADINGS = ["Date", "Document Name", "Issuer", "Document Type", "Run As-Of", "Source"];
const DOCUMENT_TYPE_LABELS: Record<string, string> = {
  "htm.jsonl": "HTML (extracted)",
  "html.jsonl": "HTML (extracted)",
};
const documentTypeLabel = (raw: string) => DOCUMENT_TYPE_LABELS[raw.trim().toLowerCase()] ?? raw;
const labelFor = (doc: EvidenceDocument) =>
  `Open Evidence for ${doc.documentName}, ${doc.issuerName}`;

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
  const rows = reply.documents
    .filter((doc) => matchesEvidenceDoc(doc, filters))
    .map((doc) => ({
      label: doc.date ?? "–",
      cells: [
        doc.documentName,
        doc.issuerName,
        documentTypeLabel(doc.documentType),
        doc.runAsOf,
        doc.source,
      ],
      end: (
        <Button color="link-gray" size="sm" href={doc.evidenceUrl} aria-label={labelFor(doc)}>
          Open Evidence
        </Button>
      ),
    }));
  const status = `Showing ${String(rows.length)} of ${String(reply.totalCount)} document${reply.totalCount === 1 ? "" : "s"}`;
  return (
    <>
      <p role="status" className="m-0 text-small text-text-secondary tabular-nums">
        {status}
      </p>
      {rows.length === 0 ? (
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
          <ChartTable caption="Evidence hub" head={HEADINGS} rows={rows} endHeading="Evidence" />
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
      <CleanEmptyState
        title="No source documents recorded"
        description="Documents appear after runs publish."
      />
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
