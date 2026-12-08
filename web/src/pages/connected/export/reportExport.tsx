import type { ReactElement } from "react";
import { type Mode } from "../api";
import { type PublishedRun, type Snapshot } from "../publishedReport";
import { type ReportView } from "../reportView";
import {
  covenantRefinancing,
  distressedRestructuring,
  earningsUpdate,
  portfolioDecision,
  purposeDocument,
  relativeValue,
} from "./purposeReport";
import {
  EXPORT_TEMPLATES,
  containsRunIdentifier,
  exportRoute,
  prepareReportExport,
  publicationText,
  type ExportId,
} from "./reportExportMeta";

export { containsRunIdentifier, exportRoute, type ExportId };

type PrintDocument = {
  issuer: string;
  ticker: string;
  date: string;
  period: string;
  pathway: string;
  scope: string;
  restrictions: string[];
  content: ReactElement;
};

type Composer = (
  view: ReportView,
  run: PublishedRun,
  privateIds: readonly string[],
) => PrintDocument | null;

const composers: Record<ExportId, Composer> = {
  "earnings-update": purpose(earningsUpdate),
  "relative-value": purpose(relativeValue),
  "covenant-refinancing": purpose(covenantRefinancing),
  "distressed-restructuring": purpose(distressedRestructuring),
  "portfolio-decision": purpose(portfolioDecision),
};

export type ReportExport =
  | { state: "unavailable"; reason: string }
  | {
      state: "ready";
      id: ExportId;
      name: string;
      document: PrintDocument;
      qualifiers: string[];
      previewNote: string;
      privateIds: readonly string[];
    };

type Availability = {
  options: { id: ExportId; name: string }[];
  reason: string;
  resolve: (id: ExportId) => ReportExport;
};

function purpose(compose: Parameters<typeof purposeDocument>[0]): Composer {
  return (view, run, privateIds) =>
    purposeDocument(compose, view, run, (value) => publicationText(value, privateIds));
}

function unavailable(reason: string): Availability {
  return { options: [], reason, resolve: () => ({ state: "unavailable", reason }) };
}

export function reportExports(
  snapshot: Snapshot | null | undefined,
  folder: string,
  mode: Mode,
): Availability {
  const prepared = prepareReportExport(snapshot, folder, mode);
  if (!prepared.ok) return unavailable(prepared.reason);
  const { run, view, privateIds, previewNote, ids, qualifiers } = prepared;
  const options = ids.map((id) => ({ id, name: EXPORT_TEMPLATES[id].name }));
  const documents = new Map(ids.map((id) => [id, composers[id](view, run, privateIds)]));
  const available = options.filter(({ id }) => documents.get(id));
  return {
    options: available,
    reason: options[0] ? EXPORT_TEMPLATES[options[0].id].missingFinding : "",
    resolve(id: ExportId): ReportExport {
      if (!documents.has(id)) {
        return {
          state: "unavailable",
          reason: "There is no released PDF format for this pathway at that address.",
        };
      }
      const document = documents.get(id);
      return document
        ? {
            state: "ready",
            id,
            name: EXPORT_TEMPLATES[id].name,
            document,
            qualifiers,
            previewNote,
            privateIds,
          }
        : { state: "unavailable", reason: EXPORT_TEMPLATES[id].missingFinding };
    },
  };
}
