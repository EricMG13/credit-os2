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
