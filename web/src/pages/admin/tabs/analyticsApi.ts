import { RequestError, request } from "../../connected/api";

type Counts = Record<string, number>;

type Turnaround = {
  count: number;
  p50_ms: number | null;
  p95_ms: number | null;
};

export type OperationsAnalytics = {
  turnaround: { overall: Turnaround; by_pathway: Record<string, Turnaround> };
  failures_by_status: { run: Counts; module: Counts };
  trust_mix: { evidence: Counts; grounding: Counts; readiness: Counts };
  blank_proposal_causes: Counts;
  research_note_adoption_count: number;
  human_model_agreement: { agrees: number; differs: number; count: number };
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isCounts(value: unknown): value is Counts {
  return isRecord(value) && Object.values(value).every(isCount);
}

function isTurnaround(value: unknown): value is Turnaround {
  return (
    isRecord(value) &&
    isCount(value.count) &&
    (value.p50_ms === null || isCount(value.p50_ms)) &&
    (value.p95_ms === null || isCount(value.p95_ms))
  );
}

function isOperationsAnalytics(value: unknown): value is OperationsAnalytics {
  if (!isRecord(value)) return false;
  const { turnaround, failures_by_status, trust_mix, human_model_agreement } = value;
  return (
    isRecord(turnaround) &&
    isTurnaround(turnaround.overall) &&
    isRecord(turnaround.by_pathway) &&
    Object.values(turnaround.by_pathway).every(isTurnaround) &&
    isRecord(failures_by_status) &&
    isCounts(failures_by_status.run) &&
    isCounts(failures_by_status.module) &&
    isRecord(trust_mix) &&
    isCounts(trust_mix.evidence) &&
    isCounts(trust_mix.grounding) &&
    isCounts(trust_mix.readiness) &&
    isCounts(value.blank_proposal_causes) &&
    isCount(value.research_note_adoption_count) &&
    isRecord(human_model_agreement) &&
    isCount(human_model_agreement.agrees) &&
    isCount(human_model_agreement.differs) &&
    isCount(human_model_agreement.count)
  );
}

export async function getOperationsAnalytics(signal: AbortSignal, since?: string) {
  const query = since === undefined ? "" : `?${new URLSearchParams({ since }).toString()}`;
  const value = await request<unknown>(`/admin/api/analytics${query}`, { signal });
  if (!isOperationsAnalytics(value)) {
    throw new RequestError("The analytics response could not be read.", 502);
  }
  return value;
}
