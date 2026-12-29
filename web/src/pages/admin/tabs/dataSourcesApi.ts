import { postJson, request, RequestError } from "../../connected/api";

const QUEUE = "/admin/api/data/unmatched";
export const APPROVE_FIGI = "/admin/api/data/batch-approve-figi";

export type IdentityCandidate = {
  id: number;
  raw_name: string;
  candidate_issuer_id: string | null;
  figi: string | null;
  match_kind: string;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCandidate(value: unknown): value is IdentityCandidate {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    Number.isSafeInteger(value.id) &&
    value.id > 0 &&
    typeof value.raw_name === "string" &&
    (typeof value.candidate_issuer_id === "string" || value.candidate_issuer_id === null) &&
    (typeof value.figi === "string" || value.figi === null) &&
    typeof value.match_kind === "string"
  );
}

export async function loadIdentityCandidates(): Promise<IdentityCandidate[]> {
  const reply = await request<unknown>(QUEUE);
  const candidates =
    isRecord(reply) && Array.isArray(reply.candidates) ? (reply.candidates as unknown[]) : null;
  if (!candidates || !candidates.every(isCandidate)) {
    throw new Error("The match queue returned an unreadable response.");
  }
  if (new Set(candidates.map(({ id }) => id)).size !== candidates.length) {
    throw new Error("The match queue returned duplicate candidates.");
  }
  return candidates.map((row) => ({
    ...row,
    candidate_issuer_id: row.candidate_issuer_id?.trim() || null,
    figi: row.figi?.trim() || null,
  }));
}

export async function approveExactFigi(candidateIds: number[], reason: string) {
  const reply = await request<unknown>(
    APPROVE_FIGI,
    postJson({ candidate_ids: candidateIds, reason }),
  );
  const invalid = () => new Error("The service did not confirm the batch result.");
  if (!isRecord(reply) || !Array.isArray(reply.approved) || !isRecord(reply.rejected)) {
    throw invalid();
  }

  const unresolved = new Set(candidateIds);
  const outcomes = new Map<number, string | null>();
  for (const id of reply.approved as unknown[]) {
    if (typeof id !== "number" || !unresolved.delete(id)) throw invalid();
    outcomes.set(id, null);
  }
  for (const [key, rejection] of Object.entries(reply.rejected)) {
    const id = Number(key);
    if (String(id) !== key || !unresolved.delete(id) || typeof rejection !== "string" || !rejection)
      throw invalid();
    outcomes.set(id, rejection);
  }
  if (unresolved.size > 0) throw invalid();
  return outcomes;
}

export function isAdminAuthError(error: unknown) {
  return error instanceof RequestError && (error.status === 401 || error.status === 403);
}

export function dataSourcesError(error: unknown, resource: string) {
  if (isAdminAuthError(error)) return "An authenticated Admin session is required.";
  if (error instanceof RequestError && (error.status === 404 || error.status === 501)) {
    return `${resource} is unavailable on this service.`;
  }
  return `${resource} could not be confirmed.`;
}

const ADMIN_CONNECTORS = "/admin/api/data/connectors";
const ANALYST_SOURCES = "/connected/iq/data-sources";
export const SOURCE_RIGHTS = [
  "display",
  "model_processing",
  "retention",
  "quote",
  "export",
  "onward_distribution",
] as const;
export type SourceRights = Record<(typeof SOURCE_RIGHTS)[number], boolean>;
type Field = { fieldId: string; label: string; unit: string; limitations: string };
type AnalystDataSourceField = Field & { rights?: SourceRights };

export type AdminConnector = {
  connector_id: string;
  display_name: string;
  status: string;
  last_success_at: string | null;
};
type AnalystSource = {
  connectorId: string;
  displayName: string;
  sourceClass: string;
  cutoffPolicy: string;
  freshness: string;
  coverage: string[];
  fields: AnalystDataSourceField[];
  rights: SourceRights;
};
export type ConnectorAction = "apply_repair" | "suspend" | "approve";
type PermissionValue = boolean | string | null | (number | string)[];
type PermissionChange = { before: PermissionValue; after: PermissionValue };
export type ConnectorImpact = {
  connectorId: string;
  currentRev: number;
  currentStatus: string;
  proposedAction: ConnectorAction;
  affectedDraftCount: number;
  affectedEditionCount: number;
  cacheInvalidationCount: number;
  impactDigest: string;
  permissionDelta: [string, PermissionChange][];
};
const repairStatuses = {
  apply_repair: "approved",
  approve: "approved",
  suspend: "suspended",
  retire: "retired",
  validate: "validated",
} as const;
type RepairRequest = {
  expectedRev: number;
  expectedImpactDigest: string;
  operationId: string;
  action: ConnectorAction;
  reason: string;
};
type Observation = {
  connectorId: string;
  observationId: string;
  period: string;
  unit: string;
  scale: string;
  currency: string | null;
  status: string;
  definition: string;
  limitations: string;
  displayText?: string | null;
  valueText: string | null;
  rights: SourceRights;
};

const isText = (value: unknown): value is string => typeof value === "string";
const nullableText = (value: unknown): value is string | null => value === null || isText(value);
const isCount = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const isList = <T>(value: unknown, item: (entry: unknown) => entry is T): value is T[] =>
  Array.isArray(value) && value.every(item);
const isRights = (value: unknown): value is SourceRights =>
  isRecord(value) && SOURCE_RIGHTS.every((key) => typeof value[key] === "boolean");
const isField = (value: unknown): value is Field =>
  isRecord(value) && [value.fieldId, value.label, value.unit, value.limitations].every(isText);
const isAnalystField = (value: unknown): value is AnalystDataSourceField =>
  isRecord(value) && (value.rights === undefined || isRights(value.rights)) && isField(value);
const invalidSource = () => new RequestError("The data source response could not be read.", 502);

function decode(value: unknown): unknown {
  if (!isText(value)) return value;
  try {
    return JSON.parse(value) as unknown;
  } catch {
    throw invalidSource();
  }
}

function connectorRows(reply: unknown): unknown[] {
  if (!isRecord(reply) || !Array.isArray(reply.connectors)) throw invalidSource();
  return reply.connectors;
}

export async function loadAdminConnectors(): Promise<AdminConnector[]> {
  const reply = await request<unknown>(ADMIN_CONNECTORS);
  return connectorRows(reply).map((row) => {
    if (!isRecord(row)) throw invalidSource();
    const { connector_id, display_name, status, last_success_at } = row;
    if (
      !isText(connector_id) ||
      !isText(display_name) ||
      !isText(status) ||
      !nullableText(last_success_at) ||
      !isList(decode(row.fields), isField) ||
      !isRights(decode(row.rights_json)) ||
      !isRecord(decode(row.audience_json)) ||
      !isList(decode(row.supported_dimensions_json), isText)
    ) {
      throw invalidSource();
    }
    return { connector_id, display_name, status, last_success_at };
  });
}

const isAudienceMember = (value: unknown): value is number | string =>
  isText(value) || isCount(value);
const isPermissionValue = (value: unknown): value is PermissionValue =>
  nullableText(value) || typeof value === "boolean" || isList(value, isAudienceMember);
const isPermissionChange = (value: unknown): value is PermissionChange =>
  isRecord(value) && isPermissionValue(value.before) && isPermissionValue(value.after);

function fieldChanges(value: unknown): ConnectorImpact["permissionDelta"] {
  if (!isRecord(value)) throw invalidSource();
  return Object.entries(value).flatMap(([field, change]) => {
    if (!isRecord(change)) throw invalidSource();
    const { before, after } = change;
    if ((before !== null && !isRights(before)) || (after !== null && !isRights(after))) {
      throw invalidSource();
    }
    return SOURCE_RIGHTS.flatMap((right): ConnectorImpact["permissionDelta"] => {
      const previous = before?.[right] ?? null;
      const next = after?.[right] ?? null;
      return previous === next ? [] : [[`${field}: ${right}`, { before: previous, after: next }]];
    });
  });
}

function permissionChanges(value: unknown): ConnectorImpact["permissionDelta"] {
  if (!isRecord(value)) throw invalidSource();
  return Object.entries(value).flatMap(([key, change]): ConnectorImpact["permissionDelta"] => {
    if (key === "fields") return fieldChanges(change);
    if (!isPermissionChange(change)) throw invalidSource();
    return [[key, change]];
  });
}

type ImpactReply = Omit<ConnectorImpact, "permissionDelta"> & { permissionDelta: unknown };

function isImpact(value: unknown, id: string, action: ConnectorAction): value is ImpactReply {
  return (
    isRecord(value) &&
    value.connectorId === id &&
    value.proposedAction === action &&
    isText(value.currentStatus) &&
    isText(value.impactDigest) &&
    /^[0-9a-f]{64}$/u.test(value.impactDigest) &&
    [value.currentRev, value.affectedDraftCount, value.affectedEditionCount].every(isCount) &&
    isCount(value.cacheInvalidationCount)
  );
}

export async function previewConnectorImpact(
  id: string,
  action: ConnectorAction,
): Promise<ConnectorImpact> {
  const result = await request<unknown>(
    `${ADMIN_CONNECTORS}/${encodeURIComponent(id)}/impact-preview?action=${encodeURIComponent(action)}`,
  );
  if (!isImpact(result, id, action)) throw invalidSource();
  return { ...result, permissionDelta: permissionChanges(result.permissionDelta) };
}

export async function applyConnectorRepair(id: string, body: RepairRequest): Promise<void> {
  const result = await request<unknown>(
    `${ADMIN_CONNECTORS}/${encodeURIComponent(id)}/repair`,
    postJson(body),
  );
  if (
    !isRecord(result) ||
    result.connectorId !== id ||
    result.status !== repairStatuses[body.action] ||
    !isCount(result.rev) ||
    result.rev !== body.expectedRev + 1 ||
    typeof result.replayed !== "boolean"
  ) {
    throw invalidSource();
  }
}

export function isStalePreview(error: unknown) {
  return error instanceof RequestError && error.status === 409 && error.message === "stale_preview";
}

function isAnalystSource(value: unknown): value is AnalystSource {
  return (
    isRecord(value) &&
    [value.connectorId, value.displayName, value.sourceClass].every(isText) &&
    [value.cutoffPolicy, value.freshness].every(isText) &&
    isList(value.coverage, isText) &&
    isList(value.fields, isAnalystField) &&
    isRights(value.rights)
  );
}

export async function loadAnalystDataSources(signal?: AbortSignal): Promise<AnalystSource[]> {
  const rows = connectorRows(await request<unknown>(ANALYST_SOURCES, { signal }));
  if (!isList(rows, isAnalystSource)) throw invalidSource();
  return rows;
}

const displayableStatuses = new Set(["fresh", "stale", "partial", "missing", "incompatible"]);

function isPermittedObservation(value: unknown, id: string, obs: string): value is Observation {
  return (
    isRecord(value) &&
    value.connectorId === id &&
    value.observationId === obs &&
    isText(value.period) &&
    isText(value.status) &&
    displayableStatuses.has(value.status) &&
    [value.unit, value.scale, value.definition, value.limitations].every(isText) &&
    [value.currency, value.valueText].every(nullableText) &&
    (value.displayText === undefined || nullableText(value.displayText)) &&
    isRights(value.rights) &&
    value.rights.display
  );
}

export async function loadAnalystObservation(id: string, obs: string, signal?: AbortSignal) {
  if ([id, obs].some((part) => part === "." || part === "..")) throw invalidSource();
  const result = await request<unknown>(
    `${ANALYST_SOURCES}/${encodeURIComponent(id)}/observations/${encodeURIComponent(obs)}`,
    { signal },
  );
  const item = isRecord(result) ? result.observation : null;
  if (!isPermittedObservation(item, id, obs)) throw invalidSource();
  return item;
}
