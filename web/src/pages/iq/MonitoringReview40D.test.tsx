import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import {
  clearPendingPublish,
  type DocPin,
  type DocPinInput,
  type Note,
} from "../connected/api/notesApi";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import type { WorkspaceFlagsReply } from "./selectionTypes";
H.installIqTestCleanup();
afterEach(() => [1, 2].forEach(clearPendingPublish));
const NOTES = ["", "connected", "iq", "notes"].join("/");
const CLAIM = "claim-lev-1";
const MANUAL = "No external live market feeds configured — use What changed for manual comparison.";
const flags: WorkspaceFlagsReply = {
  workspacePreview: true,
  previewSendEnabled: false,
  selectionWritesEnabled: false,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [],
};
const first: Note = {
  id: 1,
  rev: 1,
  author_id: 7,
  issuer_id: "acme",
  title: "Acme credit",
  text: "Liquidity covers the next maturity.",
  status: "draft",
  mnpi_label: "public",
  supersedes_id: null,
  snapshot_revision_id: null,
  snapshot_html_sha256: null,
};
const pre = {
  docId: "pre",
  issuerId: "acme",
  instrumentId: "TRANCHE-A",
  evidenceUrl: "/report/acme#evidence/sources/-/file-0",
  title: "Preliminary terms",
  stage: "preliminary" as const,
};
const exec = {
  ...pre,
  docId: "exec",
  evidenceUrl: "/report/acme#evidence/sources/-/file-1",
  title: "Executed terms sheet",
  stage: "executed" as const,
};
const spread = (delta: string) => ({
  eventId: `spread-${delta}`,
  reasonSummary: `Spread widened +${delta} bps`,
  triggerKind: "signal_spread",
  evidence: { deltaBps: delta, summary: "Secondary spread widened." },
});
const moved = spread("45");
const closed = spread("60");
const terms = {
  eventId: "terms",
  triggerKind: "executed_terms",
  reasonSummary: "Executed TRANCHE-A terms",
  evidence: {
    preliminaryUrl: pre.evidenceUrl,
    executedUrl: exec.evidenceUrl,
    summary: "Final terms released.",
  },
};
const reason = "No change to cash flow.";
const noChange = { ...closed, status: "no_change", dispositionReason: reason };
const revised = { ...terms, status: "revised", dispositionNoteId: 2 };
type Finding = typeof moved | typeof terms;
const controls = { canNoChange: true, canRevise: true, canMarkRevised: true };
const grant = { display: true, process: true, quote: true, redistribute: true, export: true };
const digest = (rev: string) => rev.padStart(64, "0");
const preview = {
  authorityState: "d04a_controlled_proof",
  resolverStatus: "ready",
  eligible: true,
  blockingReasons: [],
  claims: [],
  unsupportedOperations: [],
  intendedAudience: [9],
  availableAudience: [{ id: 9, label: "Reader" }],
  trace: { policyDigest: "a".repeat(64), contentDigest: "b".repeat(64), pins: [] },
};
const button = (name: string) => screen.getByRole("button", { name });
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const focus = () => act(() => void window.dispatchEvent(new Event("focus")));
const publish = async () => {
  await waitFor(() => expect(button("Publish")).toBeEnabled());
  await press("Publish");
};
const fill = (control: HTMLElement, value: string) =>
  fireEvent.change(control, { target: { value } });
const pin = async (id: string) => {
  fill(await screen.findByLabelText("Document to pin"), id);
  await press("Pin current basis");
};
const workspace = (id: number, viewerId: number, key: string) => {
  const search = `?mode=note&noteId=${String(id)}`;
  return <IqChat {...{ key, search, viewerId, flags }} iqNoteWritesEnabled />;
};
function reviewRow(summary: HTMLElement) {
  const row = summary.closest("li");
  if (!row) throw new Error("Review row missing.");
  return within(row);
}
it("EX-40E-01 publishes a claim-bound successor, preserves history and evicts stale reviews", async () => {
  let viewer = 7;
  const notes = new Map([[1, first]]);
  const pins = new Map<number, DocPin>();
  const reviews = new Map<number, { token?: string; open: Finding[]; history: Finding[] }>();
  const attempts: unknown[] = [];
  const late = H.makeDeferred();
  let reviewRequests = 0;
  const project = (id: number, token: string | undefined, open: Finding[], ...history: Finding[]) =>
    reviews.set(id, { token, open, history });
  function metadata(note: Note) {
    const reply = reviews.get(note.id);
    return { ...note, openReviewCount: reply?.open.length, reviewStateToken: reply?.token };
  }
  H.mockFetch((input, init) => {
    const url = new URL(H.urlOf(input), "https://example.test");
    if (url.pathname === NOTES) {
      if (init?.method !== "POST")
        return H.jsonReply({ notes: viewer === 10 ? [] : [...notes.values()].map(metadata) });
      const body = H.parseRequestBody(init) as Pick<Note, "title" | "text" | "supersedes_id">;
      const prior = notes.get(body.supersedes_id ?? 0);
      if (!prior) throw new Error("Missing predecessor.");
      const draft: Note = { ...first, ...body, id: notes.size + 1 };
      const basis = pins.get(prior.id);
      if (basis && prior.status === "published") pins.set(draft.id, basis);
      notes.set(draft.id, draft);
      return H.jsonReply(draft, 201);
    }
    if (!url.pathname.startsWith(NOTES + "/")) return H.pendingResponse();
    const [rawId, action, eventId] = url.pathname.slice(NOTES.length + 1).split("/");
    const id = Number(rawId);
    const note = notes.get(id);
    if (!note || viewer === 10) return H.jsonReply({ error: "not_found" }, 404);
    if (action === "doc-pins") {
      if (init?.method === "POST") {
        const body = H.parseRequestBody(init) as DocPinInput;
        expect(body.expected_rev).toBe(note.rev);
        const doc = body.doc_id === "pre" ? pre : exec;
        if (doc === exec) expect(body.claim_id).toBe(CLAIM);
        pins.set(id, { ...doc, claimId: body.claim_id ?? null, role: body.role });
        notes.set(id, { ...note, rev: note.rev + 1 });
        return H.jsonReply({ rev: note.rev + 1, doc_id: doc.docId, replayed: false });
      }
      return H.jsonReply({
        noteId: id,
        availableDocuments: [pre, exec],
        pins: [pins.get(id)].filter(Boolean),
      });
    }
    if (action === "reviews") {
      if (eventId) {
        expect(eventId).toBe("spread-60");
        expect(H.parseRequestBody(init)).toMatchObject({ disposition: "no_change", reason });
        project(1, "after-no-change", [moved, terms], noChange);
        return H.jsonReply({ event: noChange });
      }
      reviewRequests += 1;
      const reply = reviews.get(id);
      if (!reply) throw new Error("Unexpected review request.");
      const permissions = {
        eventRev: 1,
        originNoteId: 1,
        status: "open",
        ...(viewer === 7 ? controls : {}),
      };
      const response = H.jsonReply({
        noteId: id,
        reviewStateToken: reply.token,
        openCount: reply.open.length,
        openItems: reply.open.map((event) => ({
          ...event,
          ...permissions,
        })),
        historyItems: reply.history,
        feedsAllowlistEmpty: true,
        manualFallback: MANUAL,
      });
      return reply.token === "one-revalidating" ? late.promise.then(() => response) : response;
    }
    if (action === "publish-preview")
      return H.jsonReply({ ...preview, previewDigest: digest(url.searchParams.get("rev") ?? "") });
    if (action === "publish") {
      const body = H.parseRequestBody(init) as {
        operation_id: string;
        rev: number;
        addressed_event_ids?: string[];
      };
      expect(body).toMatchObject({ rev: note.rev, preview_digest: digest(String(note.rev)) });
      if (id === 2) {
        attempts.push(body);
        expect(body.addressed_event_ids).toEqual(["terms"]);
        if (pins.get(2)?.docId !== "exec")
          return H.jsonReply({ error: "executed_basis_required" }, 422);
        if (attempts.length === 2) return H.jsonReply({ error: "temporary_failure" }, 503);
        expect(body).toEqual(attempts[1]);
        const prior = notes.get(1);
        if (prior) prior.status = "superseded";
        project(1, "e1-history", [], noChange, revised);
        project(2, "e2-open", [moved], revised);
      }
      const published: Note = {
        ...note,
        status: "published",
        rev: note.rev + 1,
        publicationStatus: "published",
        rights: { ...grant, components: [] },
        publicationReceipt: {
          authorId: 7,
          publishedAt: "2026-12-28T12:00:00Z",
          eligibleRowsOnly: false,
          intendedAudience: [9],
          omittedOperations: [],
          trace: { ...preview.trace, operationId: body.operation_id },
        },
      };
      notes.set(id, published);
      return H.jsonReply(published);
    }
    if (action) throw new Error(`Unexpected notes route: ${action}`);
    return H.jsonReply(metadata(note));
  });
  const view = render(workspace(1, viewer, "draft"));
  const open = (id: number, key: string) => view.rerender(workspace(id, viewer, key));
  await pin("pre");
  expect(await screen.findByRole("link", { name: pre.title })).toBeVisible();
  // Seed the author’s claim binding on the draft before publication.
  pins.set(1, { ...pre, claimId: CLAIM, role: "current_basis" });
  await publish();
  await screen.findByRole("heading", { name: "Published edition" });
  viewer = 9;
  open(1, "reader-e1");
  expect(await screen.findByText(first.text)).toBeVisible();
  expect(screen.getByLabelText(/copies cannot be recalled/u)).not.toBeChecked();
  expect(button("Download offline HTML")).toBeDisabled();
  viewer = 7;
  project(1, "e1-open", [moved, closed, terms]);
  open(1, "author-e1");
  fireEvent.click(screen.getByRole("tab", { name: "Published" }));
  expect(await screen.findByText("3 reviews open")).toBeVisible();
  await press("Open edition");
  expect(reviewRequests).toBe(0);
  await press("Assess impact in note");
  const panel = within(await screen.findByRole("region", { name: "Edition reviews" }));
  expect(panel.getByText(MANUAL)).toBeVisible();
  expect(panel.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
    pre.evidenceUrl,
    exec.evidenceUrl,
  ]);
  const row = reviewRow(panel.getByText("+60 bps"));
  fireEvent.click(row.getByRole("button", { name: "Record No change" }));
  expect(row.getByRole("alert")).toHaveTextContent("Enter a reason");
  fill(row.getByRole("textbox"), reason);
  fireEvent.click(row.getByRole("button", { name: "Record No change" }));
  await screen.findByText("Review history");
  const linked = reviewRow(screen.getByText(terms.evidence.summary));
  fireEvent.click(linked.getByRole("button", { name: "Start linked revision" }));
  expect(await screen.findByText(/Claim claim-lev-1/u)).toBeVisible();
  const addressed = () => screen.getByRole("checkbox", { name: terms.reasonSummary });
  await waitFor(() => expect(addressed()).not.toBeChecked());
  fireEvent.click(addressed());
  await publish();
  expect(await screen.findByText(/Pin the executed document as the current basis/u)).toBeVisible();
  await pin("exec");
  await publish();
  await screen.findByRole("button", { name: "Complete receipt" });
  fireEvent.click(addressed());
  await press("Complete receipt");
  expect(await screen.findByText("+45 bps")).toBeVisible();
  open(1, "author-history");
  await press("Assess impact in note");
  fireEvent.click(await screen.findByText("Review history"));
  expect(screen.getByText(reason)).toBeVisible();
  expect(screen.getByText("Revised")).toBeVisible();
  viewer = 9;
  open(2, "reader-e2");
  await press("Assess impact in note");
  expect(await screen.findByText("+45 bps")).toBeVisible();
  const writes = /Record No change|Mark Revised|linked revision/u;
  expect(screen.queryByRole("button", { name: writes })).toBeNull();
  project(2, "two", [moved, closed]);
  focus();
  expect(await screen.findByText("+60 bps")).toBeVisible();
  const before = reviewRequests;
  project(2, "one-revalidating", [closed]);
  focus();
  await waitFor(() => expect(reviewRequests).toBeGreaterThan(before));
  expect(screen.queryByText("+60 bps")).toBeNull();
  project(2, "one-replaced", [terms]);
  focus();
  expect(await screen.findByText(terms.evidence.summary)).toBeVisible();
  await act(() => void late.resolve(new Response()));
  expect(screen.getByText(terms.evidence.summary)).toBeVisible();
  project(2, undefined, []);
  focus();
  await waitFor(() => expect(screen.queryByLabelText("Edition reviews")).toBeNull());
  viewer = 7;
  const prior = notes.get(2);
  if (!prior) throw new Error("Missing published edition.");
  const passage = {
    id: 1,
    author_id: 7,
    source_session_id: null,
    source_message_id: null,
    source_label: "public",
    verification_state: "unchecked",
    body: "Prior kept passage",
    created_at: "2026-12-28T12:00:00Z",
  } as const;
  Object.assign(prior, { status: "withdrawn", canCreateReplacement: true, entries: [passage] });
  open(2, "withdrawn");
  fill(await screen.findByLabelText("Replacement title"), "Acme replacement");
  fill(screen.getByLabelText("Replacement text"), "New analyst assessment.");
  await press("Create replacement draft");
  expect(await screen.findByText("No document pinned.")).toBeVisible();
  expect(screen.getByLabelText("Note text")).toHaveValue("New analyst assessment.");
  expect(screen.queryByText(passage.body)).toBeNull();
  viewer = 10;
  open(2, "restricted");
  expect(await screen.findByText("This note is unavailable.")).toHaveFocus();
  const tree = screen.getByRole("tabpanel", { name: "Note" }).innerHTML;
  open(999999, "unknown");
  expect(await screen.findByText("This note is unavailable.")).toHaveFocus();
  expect(screen.getByRole("tabpanel", { name: "Note" }).innerHTML).toBe(tree);
});
