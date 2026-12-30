import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type * as Notes from "../connected/api/notesApi";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { enqueueKeep, setKeepQueueActor } from "./modes/keepQueue";
H.installIqTestCleanup();
afterEach(sessionStorage.clear.bind(sessionStorage));
afterEach(setKeepQueueActor.bind(undefined, null));
const NOTES = ["", "connected", "iq", "notes"].join("/");
const CLAIM = "claim-lev-1";
const MANUAL = "No external live market feeds configured — use What changed for manual comparison.";
const model = { id: "copilot-luna-xhigh", label: "Luna · Extra high", vendor: "OpenAI" } as const;
const route = { family: "GPT-6 Luna", route: "via Copilot", thinking: "Extra high" } as const;
const editor = {
  workspacePreview: true,
  previewSendEnabled: false,
  selectionWritesEnabled: false,
  activeModel: { ...model, ...route },
  catalogAlternatives: [],
} as const;
const content = { title: "Acme credit", text: "Liquidity covers the next maturity." };
const ownership = { author_id: 7, issuer_id: "acme", mnpi_label: "public" } as const;
const links = { supersedes_id: null, snapshot_revision_id: null, snapshot_html_sha256: null };
const first: Notes.Note = { id: 1, rev: 2, status: "draft", ...content, ...ownership, ...links };
const doc = (docId: string, stage: Notes.DocVersion["stage"], title: string, file: number) => {
  const evidenceUrl = `/report/acme#evidence/sources/-/file-${String(file)}`;
  return { docId, stage, title, evidenceUrl, issuerId: "acme", instrumentId: "TRANCHE-A" };
};
const pre = doc("pre", "preliminary", "Preliminary terms", 0);
const exec = doc("exec", "executed", "Executed terms sheet", 1);
const spread = (delta: string) => ({
  eventId: `spread-${delta}`,
  reasonSummary: `Spread widened +${delta} bps`,
  triggerKind: "signal_spread",
  evidence: { deltaBps: delta, summary: "Secondary spread widened." },
});
const moved = spread("45");
const closed = spread("60");
const released = "Final terms released.";
const terms = {
  eventId: "terms",
  triggerKind: "executed_terms",
  reasonSummary: "Executed TRANCHE-A terms",
  evidence: { preliminaryUrl: pre.evidenceUrl, executedUrl: exec.evidenceUrl, summary: released },
};
const reason = "No change to cash flow.";
const noChange = { ...closed, status: "no_change", dispositionReason: reason };
const revised = { ...terms, status: "revised", dispositionNoteId: 2 };
type Finding = typeof moved | typeof terms;
type PublishRequest = { operation_id: string; addressed_event_ids?: string[] };
const controls = { canNoChange: true, canRevise: true, canMarkRevised: true };
const grant = { display: true, process: true, quote: true, redistribute: true, export: true };
const digest = (rev: string) => rev.padStart(64, "0");
const audience = { intendedAudience: [9], availableAudience: [{ id: 9, label: "Reader" }] };
const checks = { eligible: true, blockingReasons: [], claims: [], unsupportedOperations: [] };
const preview = {
  authorityState: "d04a_controlled_proof",
  resolverStatus: "ready",
  ...checks,
  ...audience,
  trace: { policyDigest: "a".repeat(64), contentDigest: "b".repeat(64), pins: [] },
};
const publishedAt = "2026-12-28T12:00:00Z";
const receipt = { authorId: 7, publishedAt, eligibleRowsOnly: false, omittedOperations: [] };
const answer = H.makeMessage({ body: "Liquidity remains adequate." });
const button = (name: string) => screen.getByRole("button", { name });
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const tab = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));
const focus = () => fireEvent(window, new Event("focus"));
const readyToPublish = () => waitFor(() => expect(button("Publish")).toBeEnabled());
const publish = () => readyToPublish().then(() => press("Publish"));
const fill = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const workspace = (id: number | null, viewerId: number, key: string, navigationNonce?: number) => {
  const search = id === null ? "?mode=published" : `?mode=note&noteId=${String(id)}`;
  const sessionId = key === "draft" ? H.TEST_SID : undefined;
  const props = { search, viewerId, navigationNonce, sessionId };
  return <IqChat key={key} flags={editor} {...props} iqNoteWritesEnabled />;
};
function reviewRow(summary: HTMLElement) {
  const row = summary.closest("li");
  if (!row) throw new Error("Review row missing.");
  return within(row);
}
it("EX-40E-01 publishes a claim-bound successor, preserves history and evicts stale reviews", async () => {
  let viewer = 7;
  const notes = new Map([[1, first]]);
  const pins = new Map<number, Notes.DocPin>();
  const reviews = new Map<number, { token?: string; open: Finding[]; history: Finding[] }>();
  const attempts: unknown[] = [];
  const keeps: unknown[] = [];
  const [pinPending, previewPending] = [H.makeDeferred(), H.makeDeferred()];
  const [replacing, late] = [H.makeDeferred(), H.makeDeferred()];
  const listResponses: Promise<Response>[] = [];
  let reviewRequests = 0;
  const project = (id: number, token: string | undefined, open: Finding[], ...history: Finding[]) =>
    reviews.set(id, { token, open, history });
  function metadata(note: Notes.Note) {
    const reply = reviews.get(note.id);
    return { ...note, openReviewCount: reply?.open.length, reviewStateToken: reply?.token };
  }
  async function refresh(token: string | undefined, open: Finding[], ...history: Finding[]) {
    const before = reviewRequests;
    project(2, token, open, ...history);
    focus();
    if (token !== undefined)
      await waitFor(() => {
        expect(reviewRequests).toBeGreaterThan(before);
      });
  }
  H.mockFetch(async (input, init) => {
    const url = new URL(H.urlOf(input), "https://example.test");
    if (url.pathname === NOTES && init?.method !== "POST") {
      const items = viewer === 10 ? [] : [...notes.values()].map(metadata);
      return listResponses.shift() ?? H.jsonReply({ notes: items });
    }
    if (url.pathname === NOTES) {
      const body = H.parseRequestBody(init) as Pick<Notes.Note, "title" | "text" | "supersedes_id">;
      const prior = notes.get(body.supersedes_id ?? 0);
      if (!prior) throw new Error("Missing predecessor.");
      const draft = { ...first, ...body, id: notes.size + 1, rev: 1 };
      const basis = pins.get(prior.id);
      if (basis && prior.status === "published") pins.set(draft.id, basis);
      if (draft.id === 2) listResponses.push(H.pendingResponse());
      notes.set(draft.id, draft);
      return H.jsonReply(draft, 201);
    }
    if (url.pathname.endsWith(H.TEST_SID))
      return H.jsonReply(H.makeSession({ messages: [answer] }));
    if (!url.pathname.startsWith(NOTES + "/")) return H.pendingResponse();
    const [rawId, action, eventId] = url.pathname.slice(NOTES.length + 1).split("/");
    const id = Number(rawId);
    const note = notes.get(id);
    if (!note || viewer === 10) return H.jsonReply({ error: "not_found" }, 404);
    if (action === "keep") {
      keeps.push(H.parseRequestBody(init));
      const latest = { current_rev: note.rev, current_text: note.text };
      if (keeps.length === 1) return H.jsonReply({ error: "revision_conflict", ...latest }, 409);
      return keeps.length === 2 ? H.jsonReply({}, 503) : H.pendingResponse();
    }
    if (action === "doc-pins" && init?.method !== "POST") {
      const pin = pins.get(id);
      return Response.json({ noteId: id, availableDocuments: [pre, exec], pins: pin ? [pin] : [] });
    }
    if (action === "doc-pins") {
      const body = H.parseRequestBody(init) as Notes.DocPinInput;
      expect(body.expected_rev).toBe(note.rev);
      const doc = body.doc_id === "pre" ? pre : exec;
      if (doc === exec) expect(body.claim_id).toBe(CLAIM);
      if (id === 1) await pinPending.promise;
      pins.set(id, { ...doc, claimId: body.claim_id ?? null, role: body.role });
      notes.set(id, { ...note, rev: note.rev + 1 });
      return H.jsonReply({ rev: note.rev + 1, doc_id: doc.docId, replayed: false });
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
      const open = { eventRev: 1, originNoteId: 1, status: "open" };
      const permissions = viewer === 7 ? { ...open, ...controls } : open;
      const counts = { noteId: id, reviewStateToken: reply.token, openCount: reply.open.length };
      const openItems = reply.open.map((event) => ({ ...event, ...permissions }));
      const events = { openItems, historyItems: reply.history };
      const fallback = { feedsAllowlistEmpty: true, manualFallback: MANUAL };
      const response = H.jsonReply({ ...counts, ...events, ...fallback });
      if (reply.token === "same-count") await replacing.promise;
      if (reply.token === "late") await late.promise;
      return response;
    }
    if (action === "publish-preview") {
      const rev = url.searchParams.get("rev") ?? "";
      if (id === 1 && rev === "3") await previewPending.promise;
      return H.jsonReply({ ...preview, previewDigest: digest(rev) });
    }
    if (action === "publish") {
      const body = H.parseRequestBody(init) as PublishRequest;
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
      const trace = { ...preview.trace, operationId: body.operation_id };
      const publicationReceipt = { ...receipt, trace, intendedAudience: audience.intendedAudience };
      const rights = { ...grant, components: [] };
      const publication = { status: "published", publicationStatus: "published", rights } as const;
      const published = { ...note, ...publication, rev: note.rev + 1, publicationReceipt };
      notes.set(id, published);
      return H.jsonReply(published);
    }
    if (action) throw new Error(`Unexpected notes route: ${action}`);
    return H.jsonReply(metadata(note));
  });
  setKeepQueueActor(viewer);
  const source = { sourceSessionId: H.TEST_SID, sourceMessageId: answer.id, targetNoteId: 1 };
  for (const expectedRev of [1, first.rev])
    await enqueueKeep({ ...source, operationId: crypto.randomUUID(), expectedRev }, true);
  const view = render(workspace(1, viewer, "draft"));
  function open(id: number | null, actor: number, key: string, nonce?: number) {
    viewer = actor;
    view.rerender(workspace(id, viewer, key, nonce));
  }
  const resolve = (deferred: typeof late, response = new Response()) =>
    act(() => {
      deferred.resolve(response);
      return deferred.promise;
    });
  await readyToPublish();
  fill(await screen.findByLabelText("Document to pin"), "pre");
  await press("Pin current basis");
  expect(button("Publish")).toBeDisabled();
  tab("Ask");
  await screen.findByText(answer.body);
  expect(screen.queryByRole("button", { name: "Keep to note" })).toBeNull();
  const recovery = ["Retry Keep", "Keep to latest revision", "Keep to a new note"];
  for (const name of recovery) expect(button(name)).toBeDisabled();
  for (const name of recovery) fireEvent.click(button(name));
  expect(keeps).toHaveLength(2);
  await resolve(pinPending);
  for (const name of recovery) expect(button(name)).toBeEnabled();
  screen.getAllByRole("button", { name: "Dismiss" }).forEach((control) => fireEvent.click(control));
  await press("Keep to note");
  await waitFor(() => {
    expect(keeps.slice(2)).toMatchObject([{ expected_rev: 3 }]);
  });
  tab("Note");
  expect(await screen.findByRole("link", { name: pre.title })).toBeVisible();
  expect(button("Publish")).toBeDisabled();
  await resolve(previewPending);
  pins.set(1, { ...pre, claimId: CLAIM, role: "current_basis" });
  await publish();
  await screen.findByRole("heading", { name: "Published edition" });
  open(1, 9, "reader-e1");
  expect(await screen.findByText(first.text)).toBeVisible();
  expect(screen.getByLabelText(/copies cannot be recalled/u)).not.toBeChecked();
  expect(button("Download offline HTML")).toBeDisabled();
  open(null, 7, "author-e1");
  await screen.findByRole("button", { name: "Open edition" });
  project(1, "e1-open", [moved, closed, terms]);
  await press("Open edition");
  expect(reviewRequests).toBe(0);
  const trigger = await screen.findByRole("button", { name: "Assess impact in note" });
  act(trigger.focus.bind(trigger));
  fireEvent.click(trigger);
  const panel = within(await screen.findByRole("region", { name: "Edition reviews" }));
  expect(trigger).toHaveFocus();
  tab("Published");
  expect(await screen.findByText("3 reviews open")).toBeVisible();
  await press("Open edition");
  expect(panel.getByText(MANUAL)).toBeVisible();
  const links = panel.getAllByRole("link").map((link) => link.getAttribute("href"));
  expect(links).toEqual([pre.evidenceUrl, exec.evidenceUrl]);
  const row = reviewRow(panel.getByText("+60 bps"));
  fireEvent.click(row.getByRole("button", { name: "Record No change" }));
  expect(row.getByRole("alert")).toHaveTextContent("Enter a reason");
  fill(row.getByRole("textbox"), reason);
  fireEvent.click(row.getByRole("button", { name: "Record No change" }));
  await screen.findByText("Review history");
  const olderList = H.makeDeferred();
  listResponses.push(olderList.promise);
  tab("Published");
  await waitFor(() => {
    expect(listResponses).toHaveLength(0);
  });
  open(null, 7, "author-e1", 1);
  await press("Open edition");
  await press("Assess impact in note");
  await screen.findByText(terms.evidence.summary);
  await resolve(olderList, Response.json({ notes: [...notes.values()] }));
  expect(screen.getByText("2 reviews open")).toBeInTheDocument();
  const linked = reviewRow(screen.getByText(terms.evidence.summary));
  fireEvent.click(linked.getByRole("button", { name: "Start linked revision" }));
  expect(await screen.findByText(/Claim claim-lev-1/u)).toBeVisible();
  const addressed = () => screen.getByRole("checkbox", { name: terms.reasonSummary });
  await waitFor(() => expect(addressed()).not.toBeChecked());
  fireEvent.click(addressed());
  await publish();
  expect(await screen.findByText(/Pin the executed document as the current basis/u)).toBeVisible();
  fireEvent.click(addressed());
  await readyToPublish();
  fireEvent.click(addressed());
  fill(await screen.findByLabelText("Document to pin"), "exec");
  await press("Pin current basis");
  await publish();
  await screen.findByRole("button", { name: "Complete receipt" });
  fireEvent.click(addressed());
  await press("Complete receipt");
  expect(await screen.findByText("+45 bps")).toBeVisible();
  open(1, 7, "author-history");
  await press("Assess impact in note");
  fireEvent.click(await screen.findByText("Review history"));
  expect(screen.getByText(reason)).toBeVisible();
  expect(screen.getByText("Revised")).toBeVisible();
  open(2, 9, "reader-e2");
  await press("Assess impact in note");
  expect(await screen.findByText("+45 bps")).toBeVisible();
  expect(screen.queryByRole("button", { name: /No change|Revised|linked revision/u })).toBeNull();
  await refresh("two", [moved, closed]);
  expect(await screen.findByText("+60 bps")).toBeVisible();
  await refresh("one", [closed], revised);
  await waitFor(() => {
    expect(screen.queryByText("+45 bps")).toBeNull();
  });
  expect(await screen.findByText("+60 bps")).toBeVisible();
  await refresh("same-count", [closed]);
  expect(screen.queryByText("+60 bps")).toBeNull();
  await resolve(replacing);
  expect(await screen.findByText("+60 bps")).toBeVisible();
  await refresh("late", [closed]);
  await refresh("one-replaced", [terms]);
  expect(await screen.findByText(terms.evidence.summary)).toBeVisible();
  await resolve(late);
  expect(screen.getByText(terms.evidence.summary)).toBeVisible();
  await refresh(undefined, []);
  await waitFor(() => {
    expect(screen.queryByLabelText("Edition reviews")).toBeNull();
  });
  const prior = notes.get(2);
  if (!prior) throw new Error("Missing published edition.");
  const entrySource = { source_session_id: null, source_message_id: null };
  const entry = { id: 1, author_id: 7, source_label: ownership.mnpi_label };
  const body = { body: "Prior kept passage", verification_state: "unchecked" } as const;
  const passage = { ...entry, ...entrySource, ...body, created_at: publishedAt };
  Object.assign(prior, { status: "withdrawn", canCreateReplacement: true, entries: [passage] });
  open(2, 7, "withdrawn");
  fill(await screen.findByLabelText("Replacement title"), "Acme replacement");
  fill(screen.getByLabelText("Replacement text"), "New analyst assessment.");
  await press("Create replacement draft");
  expect(await screen.findByText("No document pinned.")).toBeVisible();
  expect(screen.getByLabelText("Note text")).toHaveValue("New analyst assessment.");
  expect(screen.queryByText(passage.body)).toBeNull();
  open(2, 10, "restricted");
  expect(await screen.findByText("This note is unavailable.")).toHaveFocus();
  const tree = screen.getByRole("tabpanel", { name: "Note" }).innerHTML;
  open(999999, 10, "unknown");
  expect(await screen.findByText("This note is unavailable.")).toHaveFocus();
  expect(screen.getByRole("tabpanel", { name: "Note" }).innerHTML).toBe(tree);
});
