import { call } from "../../iq/api";
import { postJson } from "../api";

const NOTES = "/connected/iq/notes";
const notePath = (id: number) => `${NOTES}/${String(id)}`;

type DraftContent = {
  title: string;
  text: string;
  mnpi_label: "public" | "private";
};
type Note = DraftContent & {
  id: number;
  rev: number;
  status: "draft" | "in_review" | "published" | "superseded" | "withdrawn";
  supersedes_id: number | null;
  snapshot_revision_id: number | null;
  snapshot_html_sha256: string | null;
};
type DraftInput = DraftContent & { issuer_id: string; supersedes_id?: number };

export const notesApi = {
  list: (issuerId?: string, signal?: AbortSignal) =>
    call<{ notes: readonly Note[] }>(
      issuerId === undefined ? NOTES : `${NOTES}?issuer_id=${encodeURIComponent(issuerId)}`,
      { signal },
    ),
  get: (id: number, signal?: AbortSignal) => call<Note>(notePath(id), { signal }),
  createDraft: (draft: DraftInput) => call<Note>(NOTES, postJson(draft)),
  saveDraft: (id: number, draft: DraftContent & { rev: number }) =>
    call<Note>(notePath(id), { ...postJson(draft), method: "PATCH" }),
  publish: (id: number, rev: number) => call<Note>(`${notePath(id)}/publish`, postJson({ rev })),
  withdraw: (id: number, rev: number) => call<Note>(`${notePath(id)}/withdraw`, postJson({ rev })),
} as const;
