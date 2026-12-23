import { call, listToolEvents } from "../../iq/api";
import { checkEvidence } from "../../iq/apiV2";
import type { EvidenceReply } from "../../iq/apiV2";
import { postJson } from "../api";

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

export const iqEvidenceApi = {
  check: (query: EvidenceQuery, signal?: AbortSignal) =>
    call<StructuredEvidence>("/connected/iq/evidence", { ...postJson(query), signal }),
  checkSession: checkEvidence,
  listToolEvents,
} as const;
