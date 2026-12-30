import type { SourceRights } from "../../admin/tabs/dataSourcesApi";
import { RequestError, request } from "../../connected/api";
import { callStatus, json } from "../api";

type CutoffPolicy = "as_of_date" | "accepted_utc_inclusive" | "release_vintage_inclusive";
type CapabilityKey = Record<"connectorId" | "fieldId", string>;
type CapabilityPin = CapabilityKey & { descriptorVersion: number; schemaSha256: string };
type MethodRef = { methodId: string; methodVersion: string };
export interface AppBlock extends Record<"blockId" | "kind", string> {
  order: number;
  inputBindings: { slot: string; from: string; expectedKind: string }[];
  display: { density: "compact" | "comfortable"; showWarnings: true };
  optional: boolean;
  capabilityPin: CapabilityPin | { unavailable: true } | null;
  methodRef: MethodRef | null;
  pauseRule: { trigger: "on_missing" | "on_mismatch" | "on_human_review"; mode: "pause" } | null;
}
type AppInput = { inputId: string; kind: string; required: boolean; defaultRef: null };
type Disclosure = "preserveWarnings" | "preserveExclusions" | "preserveLimitations";
type TrialLabel = "notAttempted" | "refused" | "absentFullSearch" | "unreadableEvidence";
export interface AppDefinition extends Record<"title" | "purpose" | "suggestedText", string> {
  schemaVersion: 1;
  subjectType: "issuer" | "cohort" | "instrument" | "period_review";
  audienceRequest: "private";
  defaultCutoffPolicy: CutoffPolicy;
  outputType:
    "comparison_matrix" | "metric_summary" | "evidence_brief" | "scenario_review" | "draft_note";
  updatePolicy: "manual";
  inputs: AppInput[];
  blocks: AppBlock[];
  essentialDisclosures: Record<Disclosure, true>;
  statusTaxonomy?: Record<TrialLabel, string>;
}

type FieldDimension = "valueKind" | "unit" | "scale" | "currency" | "periodKind";
type FieldMetadata = Record<"fieldId" | "label" | "schemaSha256", string>;
type AppField = FieldMetadata & Record<FieldDimension, string | null> & { rights: SourceRights };
type BlockContract = Record<"kind" | "outputKind", string> & {
  inputKinds: string[];
  capabilityPin: "required" | "optional" | "forbidden";
};
type AppMethod = MethodRef & {
  verificationStatus: string;
  available: boolean;
  unavailableReason: string | null;
};
interface AppCatalogue {
  capabilities: {
    connectorId: string;
    activeVersion: number;
    cutoffPolicy: CutoffPolicy;
    freshness: "fresh" | "stale" | "unavailable";
    fields: AppField[];
  }[];
  methods: AppMethod[];
  blockKinds: BlockContract[];
}
type LiveStatus =
  "obsolete_capability_schema" | "unverified_migration_required" | "capability_unavailable";
type SchemaPins = { pinnedVersion: number; activeVersion: number };
type SchemaDigests = { pinnedSchemaSha256: string; activeSchemaSha256: string };
type FieldChanges = Record<string, [string | null, string | null]>;
type MigrationPreview = CapabilityKey & SchemaPins & SchemaDigests & { fieldChanges: FieldChanges };
type AppRevision = { appId: string; version: number; rev: number; status: "private" | "archived" };
type MigrationInfo = { migrationPreview?: MigrationPreview };
type LiveApp = MigrationInfo & { liveStatus: LiveStatus | "current" };
type AppAccess = {
  accessRole?: "owner" | "shared" | "desk_default";
  grantedVersion?: number;
  approvedVersion?: number;
};
export type SavedApp = AppRevision & AppAccess & LiveApp & { definition: AppDefinition };
export type AppShare = Record<"shareId" | "appId" | "deskId", string> &
  Record<"recipientId" | "grantedVersion" | "grantedRosterRev", number> & {
    status: "active" | "revoked";
    revokedReason: string | null;
  };
type AppReceipt = AppRevision & { replayed: boolean };
export type StarterTemplate = MethodRef &
  Record<"templateId" | "title" | "purpose", string> & {
    heldClauses: string[];
    qualificationStatus: "verified" | "unverified_requalification_required";
  };
type QualificationExample = Record<"templateId" | "title" | "methodId" | "heldReason", string> & {
  status: "unavailable_held";
  activationAllowed: boolean;
  safeAlternative: { templateId: string; mode: string; label: string };
};
export type AppTemplatesResponse = {
  templates: StarterTemplate[];
  qualificationExamples: QualificationExample[];
};
export type InstantiateTemplateRequest = Record<"appId" | "operationId", string> &
  Partial<Pick<AppDefinition, "title" | "purpose" | "suggestedText">>;
type InstantiateTemplateResponse = Pick<StarterTemplate, "templateId" | "heldClauses"> & {
  app: AppReceipt;
};
type ScreenReceipt = AppReceipt & { screenId: string; refToken: string };
type WriteRequest = { expectedRev: number; operationId: string };
type DefinitionRequest = { operationId: string; definition: AppDefinition };
type ValidationRefusal = { code: string; path: string; message: string };
type ValidApp = {
  valid: true;
  executionOrder: string[];
  dependencyHashes: Record<string, string>;
  capabilityPins: CapabilityPin[];
};
type InvalidApp = MigrationInfo & { valid: false; refusals: ValidationRefusal[] };
type PreviewBindings = {
  issuers: string[];
  period: string | null;
  cutoffDate: string | null;
};
export type PreviewAppRequest = { bindings: PreviewBindings; simulateRestricted?: boolean } & (
  | { appId: string; expectedVersion?: number; expectedRev?: number; definition?: never }
  | { definition: AppDefinition; appId?: never; expectedVersion?: never; expectedRev?: never }
);
type PreviewRow = Record<"issuerId" | "status", string> & {
  valueText: string | null;
  displayText?: string | null;
} & Partial<Record<"period" | "unit" | "scale" | "currency" | "definition", string | null>>;
type CohortCalculationBasis = {
  includedIssuerCount: number;
  totalIssuerCount: number;
  excludedCount: number;
  exclusions: { issuerId: string; period: string | null; reason: string }[];
} & Record<"period" | "unit" | "scale" | "currency", string | null>;
type PreviewRows = {
  rows: PreviewRow[];
  warnings: string[];
  cohortMedian?: string | null;
  calculationBasis?: CohortCalculationBasis | null;
};
type UnavailableBlock = { status: "unavailable"; message: string; rows: []; warnings: [] };
type AvailableBlock = PreviewRows & { status: "available" | "sparse"; blockId: string };
type PreviewBlock = UnavailableBlock | AvailableBlock;
export interface AppPreview {
  appVersion?: number;
  appRev?: number;
  modelCalls: 0;
  blocks: PreviewBlock[];
  completionStatus: "complete" | "incomplete" | "not_run";
  completionLabel: "Complete" | "Not complete" | "Not run";
  liveStatus?: LiveStatus;
  migrationPreview?: MigrationPreview | null;
}

type DocumentRef = Record<"docId" | "revision" | "label" | "contentSha256", string>;
export type TrialDocument = DocumentRef & {
  access: "permitted" | "denied";
  readability: "readable" | "unreadable";
  clauses: Record<string, string | null>;
};
type CellStatus =
  "not_attempted" | "refused" | "unreadable_evidence" | "absent_full_search" | "found";
type CellResult = Record<"valueText" | "depHash" | "resultId", string | null>;
export type TrialCell = CellResult & {
  blockId: string;
  status: CellStatus;
  statusLabel: string;
  reused: boolean;
  replacedPriorResultId?: string;
};
export interface TrialGridRequest {
  definition: AppDefinition;
  documents: TrialDocument[];
  priorCells?: Record<string, Record<string, Partial<TrialCell>>> | null;
  trialConfirmed?: boolean;
  trialReceipt?: string | null;
}
type RowStatus = "evaluated" | "queued_for_bulk";
type TrialRow = { docId: string; label: string; rowStatus: RowStatus; cells: TrialCell[] };
type TrialCounts = Record<"trialCount" | "remainingCount" | "recheckedCount", number>;
export interface TrialGrid extends TrialCounts {
  columns: string[];
  rows: TrialRow[];
  trialLimit: 3;
  trialReceipt: string;
  bulkOfferAllowed: boolean;
  modelCalls: 0;
}

const APPS = "/connected/iq/apps";
const APP_TEMPLATES = "/connected/iq/app-templates";
const appPath = (appId: string) => `${APPS}/${encodeURIComponent(appId)}`;
const sharesPath = (appId: string) => `${appPath(appId)}/shares`;

export function appPermissionDenied(failure: unknown) {
  return (
    failure instanceof RequestError &&
    (failure.status === 401 ||
      (failure.status === 403 && failure.message !== "cross_desk_forbidden"))
  );
}

export function appUnavailableMask(failure: unknown) {
  return failure instanceof RequestError && failure.status === 404;
}

export function definitiveAppFailure(failure: unknown) {
  return failure instanceof RequestError && failure.status >= 400 && failure.status < 500;
}

export function appFailureMessage(failure: unknown, fallback: string) {
  if (failure instanceof TypeError) return "The connection to the server failed. Try again.";
  if (!(failure instanceof RequestError)) return fallback;
  if (
    failure.status === 413 ||
    (failure.status === 422 && failure.message === "trial_evidence_too_large")
  )
    return "The request is too large. Reduce the amount of input and try again.";
  switch (failure.status) {
    case 401:
      return "Your session ended. Sign in again to continue.";
    case 403:
      if (failure.message === "cross_desk_forbidden")
        return "You and the recipient must both belong to the selected desk.";
      return "You no longer have access. Ask an Admin to check your permissions.";
    case 404:
      return "This app or source is unavailable. Check your selection and try again.";
    case 409:
      if (failure.message === "stale_revision")
        return "The app changed in another session. Reopen it from Saved apps before retrying.";
      if (failure.message === "app_exists") return "This app ID is in use. Choose another app ID.";
      return "The request conflicts with the current state. Refresh before retrying.";
    case 422:
      if (failure.message === "invalid_app_id")
        return "Start the app ID with a letter. Use up to 48 lowercase letters, digits, - or _.";
      if (failure.message === "obsolete_capability_schema")
        return "A selected field has changed. Choose it again from the live catalogue.";
      if (failure.message === "unverified_migration_required")
        return "A selected field needs a verified migration. Review it with an Admin.";
      return "The request did not pass validation. Review your inputs and try again.";
    default:
      return failure.status >= 500 ? "The service is unavailable. Try again." : fallback;
  }
}

export const listAppTemplates = (signal?: AbortSignal) =>
  request<AppTemplatesResponse>(APP_TEMPLATES, { signal });
export const instantiateAppTemplate = (templateId: string, body: InstantiateTemplateRequest) =>
  request<InstantiateTemplateResponse>(
    `${APP_TEMPLATES}/${encodeURIComponent(templateId)}/instantiate`,
    json("POST", body),
  );
export const getAppCatalogue = (signal?: AbortSignal) =>
  request<AppCatalogue>("/connected/iq/app-catalogue", { signal });
export const listApps = (signal?: AbortSignal) =>
  request<{ apps: (AppRevision & AppAccess & { title: string })[] }>(APPS, { signal });
export const getApp = (id: string, signal?: AbortSignal) =>
  request<SavedApp>(appPath(id), { signal });
type AppVersion = { version: number; definition: AppDefinition; createdAt: string };
export const listAppVersions = (appId: string, signal?: AbortSignal) =>
  request<{ versions: AppVersion[] }>(`${appPath(appId)}/versions`, { signal });
export const listAppShares = (appId: string, signal?: AbortSignal) =>
  request<{ shares: AppShare[] }>(sharesPath(appId), { signal });
type RosterRequest = { expectedRosterRev: number };
export const shareApp = (
  appId: string,
  body: RosterRequest & { recipientId: number; deskId: string; grantedVersion?: number },
) =>
  request<Omit<AppShare, "revokedReason">>(sharesPath(appId), json("POST", body)).then(
    (share): AppShare => ({ ...share, revokedReason: null }),
  );
export const revokeAppShare = (appId: string, shareId: string) =>
  request<AppShare>(`${sharesPath(appId)}/${encodeURIComponent(shareId)}/revoke`, json("POST", {}));
export const cloneApp = (appId: string, body: { newAppId: string; operationId: string }) =>
  request<AppReceipt>(`${appPath(appId)}/clone`, json("POST", body));
export async function validateApp(definition: AppDefinition) {
  const { status, body } = await callStatus<ValidApp | InvalidApp>(
    `${APPS}/validate`,
    json("POST", definition),
    (status, body) => status === 422 && (body as Partial<InvalidApp> | null)?.valid === false,
  );
  if (status !== 200 && status !== 422) throw new RequestError("request_failed", status);
  return body;
}
export const createApp = (body: DefinitionRequest & { appId: string }) =>
  request<AppReceipt>(APPS, json("POST", body));
export const saveAppVersion = (appId: string, body: DefinitionRequest & WriteRequest) =>
  request<AppReceipt>(`${appPath(appId)}/versions`, json("POST", body));
export const rollbackApp = (appId: string, body: WriteRequest & { targetVersion: number }) =>
  request<AppReceipt>(`${appPath(appId)}/rollback-pointer`, json("POST", body));
export const attachScreenRef = (appId: string, body: WriteRequest & { screenId: string }) =>
  request<ScreenReceipt>(`${appPath(appId)}/screen-ref`, json("POST", body));
export const previewApp = (body: PreviewAppRequest) =>
  request<AppPreview>(`${APPS}/preview`, json("POST", body));
export const evaluateTrialGrid = (body: TrialGridRequest) =>
  request<TrialGrid>(`${APPS}/trial-grid`, json("POST", body));
