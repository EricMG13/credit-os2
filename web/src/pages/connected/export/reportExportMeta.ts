import { moduleCodeName, type Mode } from "../api";
import {
  containsReference,
  publishedRunForFolder,
  runLabels,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import { buildReportView, type ReportView } from "../reportView";
import { plainText } from "../richText";
import {
  isPurposeAvailable,
  specialistOverview,
  type PurposeTemplateId,
} from "./purposeReportMeta";

type ExportTemplateMeta = {
  name: string;
  pathways: readonly string[];
  missingFinding: string;
};

export const EXPORT_TEMPLATES = {
  "earnings-update": {
    name: "Earnings Update",
    pathways: ["earnings_update"],
    missingFinding:
      "This report has no assessable comparative earnings finding for the Earnings Update.",
  },
  "relative-value": {
    name: "Relative Value",
    pathways: ["relative_value"],
    missingFinding:
      "This report has no assessable market comparison with verified instrument, quote date and yield basis for the Relative Value PDF.",
  },
  "covenant-refinancing": {
    name: "Covenant & Refinancing Brief",
    pathways: ["covenant_refinancing"],
    missingFinding:
      "This report has no assessable covenant or funding finding for the Covenant & Refinancing Brief.",
  },
  "distressed-restructuring": {
    name: "Distressed & Restructuring Brief",
    pathways: ["distressed_restructuring"],
    missingFinding:
      "This report has no assessable distress finding for the Distressed & Restructuring Brief.",
  },
  "portfolio-decision": {
    name: "Portfolio Decision",
    pathways: ["portfolio_decision"],
    missingFinding:
      "This report has no verified terminal portfolio decision for the Portfolio Decision PDF.",
  },
} satisfies Record<PurposeTemplateId, ExportTemplateMeta>;

export type ExportId = keyof typeof EXPORT_TEMPLATES;

export type ReportExportsMeta = {
  options: { id: ExportId; name: string }[];
  reason: string;
};

export const exportHref = (id: ExportId) => `#export/${id}`;

export function exportRoute(hash: string) {
  const [section, id, extra] = hash.slice(1).split("/");
  if (section !== "export") return undefined;
  return id && extra === undefined && Object.hasOwn(EXPORT_TEMPLATES, id) ? (id as ExportId) : null;
}

export function containsRunIdentifier(value: string, identifiers: readonly string[]) {
  return identifiers.some((identifier) => {
    if (!identifier) return false;
    const token = identifier.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(
      `(?<![a-zA-Z0-9_-])(?<![a-zA-Z0-9]\\.)${token}(?![a-zA-Z0-9_-]|\\.[a-zA-Z0-9])`,
    ).test(value);
  });
}

export function publicationText(value: string, privateIds: readonly string[]) {
  const text = plainText(value).trim();
  return containsReference(text) || containsRunIdentifier(text, privateIds) ? "" : text;
}

export function previewQualification(
  value: string,
  privateIds: readonly string[],
  pathway: string | null,
) {
  const text = plainText(value).trim();
  for (const [code] of text.matchAll(/(?<![A-Za-z0-9])CP-[A-Z0-9]+(?![A-Za-z0-9])/gi)) {
    if (moduleCodeName(code.toUpperCase(), pathway)) return "";
  }
  return publicationText(text, privateIds);
}

export function reportSpecialistOverview(view: ReportView, run: PublishedRun, routeKey: string) {
  return specialistOverview(view, run, (value) => publicationText(value, [run.folder, routeKey]));
}

export function prepareReportExport(
  snapshot: Snapshot | null | undefined,
  folder: string,
  mode: Mode,
) {
  const found =
    snapshot?.reportFolder === folder && publishedRunForFolder(snapshot.workspace.runs, folder);
  if (!snapshot || !found || found[1].publicationVerified !== true) {
    return {
      ok: false as const,
      reason: "A verified report for this run is required to export a PDF.",
    };
  }
  const [key, run] = found;
  const privateIds = [folder, key];
  const previewNote = previewQualification(snapshot.preview?.reason ?? "", privateIds, run.pathway);
  if (snapshot.preview && !previewNote) {
    return {
      ok: false as const,
      reason: "The test preview qualification could not be included in the PDF.",
    };
  }
  const ids = (Object.keys(EXPORT_TEMPLATES) as ExportId[]).filter((id) =>
    (EXPORT_TEMPLATES[id].pathways as readonly string[]).includes(run.pathway ?? ""),
  );
  if (!ids.length) {
    return { ok: false as const, reason: "There is no released PDF format for this pathway." };
  }
  const view = buildReportView(snapshot, key, run);
  const safe = (value: string) => publicationText(value, privateIds);
  const qualifiers = [
    ...runLabels(view.entries, run),
    ...(snapshot.preview ? ["Test preview"] : []),
    ...(mode === "synthetic" ? ["Synthetic test"] : []),
    ...(run.executionMode === "host-session" ? ["Host session · no independent QA"] : []),
  ];
  return { ok: true as const, run, view, privateIds, previewNote, ids, safe, qualifiers };
}

export function reportExportsMeta(
  snapshot: Snapshot | null | undefined,
  folder: string,
  mode: Mode,
): ReportExportsMeta {
  const prepared = prepareReportExport(snapshot, folder, mode);
  if (!prepared.ok) return { options: [], reason: prepared.reason };
  const { ids, view, run, safe } = prepared;
  return {
    options: ids
      .filter((id) => isPurposeAvailable(id, view, run, safe))
      .map((id) => ({ id, name: EXPORT_TEMPLATES[id].name })),
    reason: ids[0] ? EXPORT_TEMPLATES[ids[0]].missingFinding : "",
  };
}
