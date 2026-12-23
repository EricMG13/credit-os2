import { postJson, request } from "../api";

const NOTES = "/connected/iq/notes";
const notePath = (id: number) => `${NOTES}/${String(id)}`;

type DraftContent = {
  title: string;
  text: string;
  mnpi_label: "public" | "private";
};
type Note = DraftContent & {
  id: number;
  issuer_id?: string | null;
  rev: number;
  status: "draft" | "in_review" | "published" | "superseded" | "withdrawn";
  supersedes_id: number | null;
  snapshot_revision_id: number | null;
  snapshot_html_sha256: string | null;
};
type DraftInput = DraftContent & { issuer_id: string; supersedes_id?: number };

export const notesApi = {
  list: (issuerId?: string, signal?: AbortSignal) =>
    request<{ notes: readonly Note[] }>(
      issuerId === undefined ? NOTES : `${NOTES}?issuer_id=${encodeURIComponent(issuerId)}`,
      { signal },
    ),
  get: (id: number, signal?: AbortSignal) => request<Note>(notePath(id), { signal }),
  createDraft: (draft: DraftInput) => request<Note>(NOTES, postJson(draft)),
  saveDraft: (id: number, draft: DraftContent & { rev: number }) =>
    request<Note>(notePath(id), { ...postJson(draft), method: "PATCH" }),
  publish: (id: number, rev: number) => request<Note>(`${notePath(id)}/publish`, postJson({ rev })),
  withdraw: (id: number, rev: number) =>
    request<Note>(`${notePath(id)}/withdraw`, postJson({ rev })),
} as const;
