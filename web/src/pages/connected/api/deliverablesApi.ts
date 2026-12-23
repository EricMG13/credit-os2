import type { AnalystState } from "../../../snapshot/types";
import type { Review } from "../export/recommendationReview";
import { postJson, request } from "../api";

function deliverable(folder: string) {
  if (!folder || folder === "." || folder === "..") throw new Error("Invalid run folder");
  return `/connected/deliverables/${encodeURIComponent(folder)}`;
}

const SNAPSHOTS = "/connected/deliverables/snapshot";
const revisionPath = (id: number) => `${SNAPSHOTS}/${String(id)}`;
type RevisionRef = { id: number; version: number; run_digest: string };
type Draft = RevisionRef & { state: "draft"; analyst_state: AnalystState };
type Edition = RevisionRef & { state: "published"; html_sha256: string };
type DraftChanges = { base_version: number; analyst_state: AnalystState };

function authoringPost(body: object, csrfToken: string): RequestInit {
  const init = postJson(body);
  const headers = new Headers(init.headers);
  headers.set("X-CSRF-Token", csrfToken);
  return { ...init, headers };
}

export const deliverablesApi = {
  getRecommendationReview: (folder: string, signal?: AbortSignal) =>
    request<Review>(`${deliverable(folder)}/recommendation-review.json`, { signal }),
  snapshotHref: (folder: string, download = false) =>
    `${deliverable(folder)}/credit-snapshot.html${download ? "?download=1" : ""}`,
  getRevision: (id: number, signal?: AbortSignal) =>
    request<Draft | Edition>(revisionPath(id), { signal }),
  createDraft: (body: { run_folder: string; run_digest: string }, csrfToken: string) =>
    request<Draft>(SNAPSHOTS, authoringPost(body, csrfToken)),
  saveDraft: (id: number, changes: DraftChanges, csrfToken: string) =>
    request<Draft>(revisionPath(id), authoringPost(changes, csrfToken)),
  publish: (id: number, baseVersion: number, csrfToken: string) =>
    request<Edition>(
      `${revisionPath(id)}/publish`,
      authoringPost({ base_version: baseVersion }, csrfToken),
    ),
} as const;
