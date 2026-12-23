import { postJson, request } from "../api";

type EvidenceOutcome = "use_run" | "use_run_with_gap" | "use_files" | "draft_run";
export type EvidenceReply = {
  outcome: EvidenceOutcome;
  label: string;
  offers: readonly EvidenceOutcome[];
  gaps: readonly { field: "event" | "period" | "instrument" | "terms_version"; reason: string }[];
  runFolder: string | null;
};

export type ToolEventReply = {
  id: number;
  messageId: number;
  seqKey: string;
  toolName: string;
  phase: "start" | "end";
  outcome: "ok" | "failed" | "refused" | "capped" | "interrupted" | null;
  at: string;
};

type EvidenceQuery = {
  issuerKey: string;
  scope?: string;
  event_id?: string;
  event_date?: string;
  period?: string;
  instrument?: string;
  terms_version?: string;
};
type Dimension = Exclude<keyof EvidenceQuery, "issuerKey">;
type DimensionVerdict =
  "verified" | "mismatch" | "not_recorded" | "not_supplied" | "not_applicable";
type StructuredEvidence = EvidenceReply & { dimensions: Record<Dimension, DimensionVerdict> };

const sessionPath = (id: string) => `/connected/iq/sessions/${encodeURIComponent(id)}`;

export const iqEvidenceApi = {
  check: (query: EvidenceQuery, signal?: AbortSignal) =>
    request<StructuredEvidence>("/connected/iq/evidence", { ...postJson(query), signal }),
  checkSession: (id: string, body: { issuerKey: string }) =>
    request<EvidenceReply>(`${sessionPath(id)}/evidence-check`, postJson(body)),
  listToolEvents: (id: string, after = 0, limit = 200, signal?: AbortSignal) => {
    const query = new URLSearchParams({ after: String(after), limit: String(limit) }).toString();
    return request<{ toolEvents: ToolEventReply[]; lastId: number; more: boolean }>(
      `${sessionPath(id)}/tool-events?${query}`,
      { signal },
    );
  },
} as const;
