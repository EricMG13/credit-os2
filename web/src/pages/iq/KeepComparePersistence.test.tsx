import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { notesApi, type Note, type TypedResultAttachmentWire } from "../connected/api/notesApi";
import { IqChat } from "./IqChat";
import * as V2 from "./apiV2";
import * as H from "./iqTestHelpers";
import CompareMatrixMode from "./modes/CompareMatrixMode";
import * as Queue from "./modes/keepQueue";
import NoteEditorMode from "./modes/NoteEditorMode";
import type { WorkspaceFlagsReply } from "./selectionTypes";

H.installIqTestCleanup();
beforeEach(() => {
  Queue.setKeepQueueActor(3);
});
afterEach(Queue.resetKeepQueueForTests);

const SID = H.TEST_SID;
const SECOND = "b".repeat(32);
const RID = "a".repeat(32);
const DIRECT = "c".repeat(32);
const MID = 11;
const NOTE = 17;
const SUCCESSOR = 23;
const NOTES = "/connected/iq/notes";
const NOTES_LIST = `${NOTES}?optional=1`;
const SESSION = `/connected/iq/sessions/${SID}`;
const RESULTS = `${SESSION}/results`;
const DETAIL = `${RESULTS}/${RID}`;
const notePath = (id: number) => `${NOTES}/${String(id)}`;
const keepPath = (id: number) => `${notePath(id)}/keep`;
const namedNote = (id: number) => `Independent credit view ${String(id)}`;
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

const cohortMembers = ["id:ISS-A", "id:ISS-B", "id:ISS-C", "id:ISS-D", "id:ISS-E", "id:ISS-F"];
const issuerNames = [
  "Alder Foods",
  "Birch Rail",
  "Cedar Tableware",
  "Dogwood Tiles",
  "Elm Ceramics",
  "Fir Packaging",
];
const dimensions = {
  metric: "Net leverage",
  period: "FY2025",
  unit: "x",
  definition: "net",
  currency: null,
  scale: null,
  instrumentScope: "issuer",
};
const basis = {
  ...dimensions,
  quantityFamily: "ratio",
  subjectIssuerId: "id:ISS-A",
  expectedInstruments: {},
} as const;
const values = ["4.2", "3.8", "4.5", "5.1", null, "3.6"] as const;
const rows = cohortMembers.map((issuerId, index) => {
  const value = values[index] ?? null;
  return {
    ...dimensions,
    issuerId,
    issuerName: issuerNames[index] ?? issuerId,
    value,
    instrumentId: null,
    definition: index === 5 ? "gross" : "net",
    display: value === null ? "Not recorded" : `${value}x`,
    eligible: index < 4,
    exclusionReason: index === 4 ? "Not recorded" : index === 5 ? "Definition mismatch" : null,
    flag: index === 5 ? "Definition mismatch" : null,
    sourceRef: `filing-note-${String(index)}`,
  };
});
const matrix: V2.CohortComparisonPayload = {
  order: "neutral",
  basis,
  cohortMembers,
  rows,
  subjectIncluded: { median: "4.35", includedCount: 4, withheld: false, withheldReason: null },
  peersOnly: { median: "4.5", includedCount: 3, withheld: false, withheldReason: null },
};
const sourcePins = cohortMembers.map((issuerKey, index) => ({
  issuerKey,
  folder: `authorised-run-${String(index)}`,
  digest: `source-digest-${String(index)}`,
  label: "public",
}));
const answer = "Synthesis ties the six issuer findings together.";
const jointWithoutMatrix = {
  answer,
  cohortMembers,
  parentResults: cohortMembers.map((topicKey, index) => ({
    topicKey,
    resultId: String(index + 1).repeat(32),
    resultVersion: 2,
    stepId: `step-${String(index + 1)}`,
    answer: `Retained evidence for ${issuerNames[index] ?? topicKey}.`,
  })),
  orderOfNames: { entryId: 59, text: "Preserve the pinned order of names." },
  comparison: null,
} satisfies V2.JointComparisonPayload;
const resultHead = {
  resultVersion: 1,
  kind: "comparison",
  reviewState: "current",
  requiresFreshDecision: false,
  sourcePins,
  reviewReason: null,
} as const;
const direct = {
  ...resultHead,
  resultId: DIRECT,
  messageId: null,
  stepId: null,
  variant: "direct",
  payload: matrix,
  comparison: matrix,
  matrix,
} as const satisfies V2.TypedComparisonItem;

function joint(matrix: V2.CohortComparisonPayload | null = null) {
  const payload = { ...jointWithoutMatrix, comparison: matrix };
  return {
    ...resultHead,
    resultId: RID,
    messageId: MID,
    stepId: "W-J",
    variant: "joint",
    reviewState: "needs_review",
    reviewReason: "An upstream source was republished.",
    payload,
    comparison: payload,
    matrix,
  } as const satisfies V2.TypedComparisonItem;
}

function attachment(result: V2.TypedComparisonItem): TypedResultAttachmentWire {
  const { resultId, resultVersion, kind, stepId, variant, payload, sourcePins, matrix } = result;
  return {
    resultId,
    resultVersion,
    kind,
    stepId,
    variant,
    structured: payload,
    sourcePins,
    claimBinding: {
      resultId,
      resultVersion,
      kind,
      stepId,
      variant,
      order: "neutral",
      cohortMembers,
      basis: matrix?.basis ?? null,
      subjectIncluded: matrix?.subjectIncluded ?? null,
      peersOnly: matrix?.peersOnly ?? null,
      rowCount: matrix?.rows.length ?? 0,
      sourcePins,
      claims:
        matrix?.rows.map(
          ({
            issuerId,
            issuerName,
            value,
            display,
            eligible,
            exclusionReason,
            flag,
            sourceRef,
          }) => ({
            issuerId,
            issuerName,
            value,
            display,
            eligible,
            exclusionReason,
            flag,
            sourceRef,
          }),
        ) ?? [],
      ...(result.variant === "joint"
        ? {
            parentResults: result.payload.parentResults,
            orderOfNames: result.payload.orderOfNames,
          }
        : {}),
    },
  };
}

function noteWire(id: number, result: V2.TypedComparisonItem, fields?: Partial<Note>): Note {
  return {
    id,
    issuer_id: null,
    title: namedNote(id),
    text: "Retained comparison summary.",
    rev: 1,
    mnpi_label: "public",
    status: "draft",
    supersedes_id: null,
    snapshot_revision_id: null,
    snapshot_html_sha256: null,
    entries: [
      {
        id: 2,
        author_id: 3,
        source_session_id: SID,
        source_message_id: result.messageId,
        source_label: "public",
        verification_state: "unchecked",
        body: "Retained comparison summary.",
        created_at: "2026-12-27T10:00:00Z",
        typed_result: attachment(result),
      },
    ],
    ...fields,
  };
}

function transcript(result = joint()) {
  return H.makeSession({
    messages: [
      H.makeMessage({
        id: MID,
        body: answer,
        isChainStep: true,
        provenance: [{ id: "pinned-citation", kind: "Cited" }],
        typedResult: {
          schemaVersion: 1,
          resultId: result.resultId,
          resultVersion: result.resultVersion,
          messageId: result.messageId,
          stepId: result.stepId,
          kind: result.kind,
          available: true,
          reviewState: result.reviewState,
          sourcePins,
          payload: result.payload,
        },
      }),
    ],
  });
}

function page(sessionId = SID, noteId?: number, enabled = true) {
  return (
    <IqChat
      flags={flags}
      sessionId={sessionId}
      iqNoteWritesEnabled={enabled}
      search={noteId === undefined ? "" : `?mode=note&noteId=${String(noteId)}`}
    />
  );
}

const changeTab = (name: string) => {
  fireEvent.click(screen.getByRole("tab", { name }));
};
const flush = (work: () => void) =>
  act(() => {
    work();
    return Promise.resolve();
  });
const writes = () =>
  vi.mocked(fetch).mock.calls.filter(([, init]) => ["POST", "PATCH"].includes(init?.method ?? ""));
const toPath = (path: string) =>
  vi.mocked(fetch).mock.calls.filter(([url]) => H.urlOf(url) === path);
const source = (result: V2.TypedComparisonItem, operationId = "keep-1") => ({
  operationId,
  sourceSessionId: SID,
  sourceMessageId: result.messageId,
  sourceResultId: result.resultId,
  sourceResultVersion: result.resultVersion,
});
const routePayload = (result: V2.TypedComparisonItem) => ({
  source_session_id: SID,
  source_message_id: result.messageId,
  source_result_id: result.resultId,
  source_result_version: result.resultVersion,
});

function receipt(init: RequestInit | undefined, note: Note) {
  const { operation_id } = H.parseRequestBody(init) as { operation_id: string };
  return H.jsonReply({ operation_id, note, replayed: false }, 201);
}

const notFound = () => H.jsonReply({ error: "not_found" }, 404);

it("waits for fresh authorization when returning to a previously opened note", async () => {
  const first = noteWire(NOTE, direct);
  const second = noteWire(SUCCESSOR, joint(), { text: "The other edition." });
  const reauthorize = H.makeDeferred();
  let revoked = false;
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case NOTES_LIST:
        return H.jsonReply({ notes: [first, second] });
      case notePath(NOTE):
        return revoked ? reauthorize.promise : H.jsonReply(first);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  expect(await screen.findByText("4.35x")).toBeVisible();
  rerender(page(SID, SUCCESSOR));
  await waitFor(() => {
    expect(toPath(notePath(SUCCESSOR))).toHaveLength(1);
    expect(screen.queryByText("4.35x")).toBeNull();
  });
  revoked = true;
  rerender(page(SID, NOTE));
  await waitFor(() => {
    expect(toPath(notePath(NOTE))).toHaveLength(2);
  });
  expect(screen.queryByText("4.35x")).toBeNull();
  expect(screen.queryByDisplayValue(first.text)).toBeNull();
  await flush(() => {
    reauthorize.resolve(notFound());
  });
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(screen.queryByText("4.35x")).toBeNull();
});

const proseAnswer = "The unrelated borrowing base remains adequate.";
const proseMessage = H.makeMessage({ id: MID + 1, seq: 2, body: proseAnswer });

function proseNote(id: number): Note {
  return noteWire(id, direct, {
    text: proseAnswer,
    entries: [
      {
        id: 3,
        author_id: 3,
        source_session_id: SID,
        source_message_id: proseMessage.id,
        source_label: "public",
        verification_state: "unchecked",
        body: proseAnswer,
        created_at: "2026-12-27T10:00:00Z",
      },
    ],
  });
}

it("retains an independent note sharing only prose with a revoked comparison note", async () => {
  const independent = proseNote(SUCCESSOR);
  const result = joint(matrix);
  const comparison = noteWire(NOTE, result);
  const mixed = {
    ...comparison,
    text: `${comparison.text}\n\n${independent.text}`,
    entries: [...(comparison.entries ?? []), ...(independent.entries ?? [])],
  };
  let revoked = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(
          H.makeSession({ messages: [...transcript(result).messages, proseMessage] }),
        );
      case RESULTS:
        return H.jsonReply({ results: revoked ? [] : [result] });
      case DETAIL:
        return H.jsonReply(result);
      case NOTES_LIST:
        return H.jsonReply({ notes: revoked ? [independent] : [mixed, independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  expect(await screen.findByText("4.35x")).toBeVisible();
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(independent.title)).toBeVisible();
  changeTab("Compare");
  expect(await screen.findByRole("region", { name: "Issuer comparison" })).toBeVisible();
  revoked = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
  changeTab("Note");
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  changeTab("Ask");
  expect(sidebar.getByText(independent.title)).toBeVisible();
  rerender(page(SID, SUCCESSOR));
  expect(await screen.findByDisplayValue(independent.text)).toBeVisible();
});

it.each([direct, joint(matrix)])(
  "keeps the scope of a $variant denial unless a subsequent snapshot withholds the whole session",
  async (result) => {
    const edition = proseNote(NOTE);
    const messages = [
      ...(result.variant === "joint" ? transcript(result).messages : []),
      proseMessage,
    ];
    const reload = H.makeDeferred();
    let revoked = false;
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return revoked ? reload.promise : H.jsonReply(H.makeSession({ messages }));
        case RESULTS:
          return H.jsonReply({ results: revoked ? [] : [result] });
        case `${RESULTS}/${result.resultId}`:
          return H.jsonReply(result);
        case NOTES_LIST:
          return H.jsonReply({ notes: [edition] });
        case notePath(NOTE):
          return H.jsonReply(edition);
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE));
    expect(await screen.findByDisplayValue(edition.text)).toBeVisible();
    changeTab("Compare");
    expect(await screen.findByRole("region", { name: "Issuer comparison" })).toBeVisible();
    revoked = true;
    await flush(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
    await waitFor(() => {
      expect(toPath(SESSION).length).toBeGreaterThan(1);
    });
    await flush(() => {
      reload.resolve(
        Response.json(H.makeSession({ messages, withheld: result.variant === "joint" })),
      );
    });
    changeTab("Ask");
    const chat = within(await screen.findByRole("list", { name: "Messages" }));
    if (result.variant === "direct") {
      expect(await chat.findByText(proseAnswer)).toBeVisible();
      changeTab("Note");
      expect(await screen.findByDisplayValue(edition.text)).toBeVisible();
    } else {
      expect(await chat.findAllByText("Unavailable")).toHaveLength(2);
      expect(chat.queryByText(proseAnswer)).toBeNull();
      changeTab("Note");
      expect(await screen.findByText("This note is unavailable.")).toBeVisible();
    }
  },
);

it("explains why the comparison Keep action is unavailable", () => {
  const { rerender } = render(<CompareMatrixMode typedResult={direct} noteWritesEnabled />);
  const notice = "Keeping to Research Notes is disabled in this workspace.";
  expect(screen.getByText("Keeping to this note is unavailable right now.")).toBeVisible();
  expect(screen.queryByText(notice)).toBeNull();
  expect(screen.queryByRole("button", { name: "Keep to note" })).toBeNull();
  rerender(<CompareMatrixMode typedResult={direct} onKeepComparison={vi.fn()} />);
  expect(screen.getByText(notice)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Keep to note" })).toBeNull();
  rerender(<CompareMatrixMode typedResult={direct} noteWritesEnabled loading />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading issuer comparison");
  expect(screen.queryByText(notice)).toBeNull();
});

it("prompts the analyst to select a session when Compare has no active chat", () => {
  render(<CompareMatrixMode workspace />);
  expect(screen.getByText("Select a session to view cohort comparisons.")).toBeVisible();
});

it.each([direct, joint(matrix), joint()])(
  "decodes the separate $variant result and note wire envelopes and reloads the kept comparison",
  async (result) => {
    const wire = noteWire(NOTE, result);
    H.mockFetch((input, init) => {
      const path = H.urlOf(input);
      if (path.startsWith(`${RESULTS}/`)) return H.jsonReply(result);
      if (path === NOTES_LIST || (path === NOTES && !init?.method))
        return H.jsonReply({ notes: [wire] });
      if (path === `${NOTES}/keep`) return receipt(init, wire);
      return H.jsonReply(wire);
    });
    const loadedResult = await V2.getSessionResult(SID, result.resultId);
    expect(V2.isCompletedComparison(loadedResult)).toBe(true);
    expect(loadedResult).toMatchObject({
      messageId: result.messageId,
      reviewReason: result.reviewReason,
      comparison: result.payload,
      matrix: result.matrix,
    });
    expect(await V2.exportSessionResult(SID, result.resultId)).toEqual(result);

    const kept = await notesApi.keepToNewNote(source(result));
    expect(H.parseRequestBody(toPath(`${NOTES}/keep`)[0]?.[1])).toEqual({
      operation_id: "keep-1",
      ...routePayload(result),
    });
    const reloaded = await notesApi.get(NOTE);
    const expected = attachment(result);
    const expectedEntry = { typed_result: expected, typedResult: expected };
    expect(reloaded.entries?.[0]).toMatchObject(expectedEntry);
    expect(kept.note.entries?.[0]).toMatchObject(expectedEntry);
    expect(kept.entries[0]).toMatchObject(expectedEntry);
    expect((await notesApi.list()).notes[0]?.entries?.[0]).toMatchObject(expectedEntry);
    const list = await notesApi.listOptional();
    expect(list.available).toBe(true);
    expect(list.notes[0]?.entries?.[0]).toMatchObject(expectedEntry);
    const write = { title: wire.title, text: wire.text, mnpi_label: wire.mnpi_label };
    const editions = await Promise.all([
      notesApi.createDraft({ ...write, supersedes_id: NOTE }),
      notesApi.saveDraft(NOTE, { ...write, rev: wire.rev }),
      notesApi.publish(NOTE, wire.rev),
      notesApi.withdraw(NOTE, wire.rev),
    ]);
    for (const edition of editions) expect(edition.entries?.[0]).toMatchObject(expectedEntry);

    render(<NoteEditorMode note={reloaded} />);
    const card = within(screen.getByRole("region", { name: "Kept comparison" }));
    expect(card.getByText("Neutral order")).toBeVisible();
    if (result.matrix) {
      expect(
        card.getAllByRole("rowheader").map((entry) => entry.textContent.replace("Subject", "")),
      ).toEqual(issuerNames);
      const summaries = within(card.getByRole("group", { name: "Cohort view" }));
      expect(summaries.getByText("4.35x")).toBeVisible();
      expect(summaries.getByText("4.5x")).toBeVisible();
      expect(summaries.getByText("computed · 4 eligible")).toBeVisible();
      expect(summaries.getByText("computed · 3 eligible")).toBeVisible();
      expect(card.getByText("Definition mismatch")).toBeVisible();
    } else {
      expect(card.getByText(answer)).toBeVisible();
      expect(card.getByText(jointWithoutMatrix.orderOfNames.text)).toBeVisible();
      fireEvent.click(card.getByText("Parent analyses"));
      expect(card.getByText("Retained evidence for Alder Foods.")).toBeVisible();
    }
    fireEvent.click(card.getByRole("button", { name: "Claim trace" }));
    const trace = within(await screen.findByRole("dialog", { name: "Comparison evidence" }));
    expect(trace.getByText(`${result.resultId} · v1`)).toBeVisible();
    expect(trace.getByText("authorised-run-3")).toBeVisible();
    if (result.variant === "joint")
      expect(trace.getByRole("list", { name: "Parent result references" })).toHaveTextContent(
        "11111111111111111111111111111111",
      );
  },
);

it("keeps exact multi-reason exclusions in a fresh note load and in its claim binding", async () => {
  const reasons = [
    "instrument scope mismatch",
    "instrument ID mismatch",
    "Conflicting issuer observations",
    "period mismatch, instrument scope mismatch",
  ];
  const comparison = {
    ...matrix,
    rows: matrix.rows.map((row, index) => {
      const reason = reasons[index];
      return reason ? { ...row, eligible: false, exclusionReason: reason } : row;
    }),
  };
  const result = { ...direct, payload: comparison, comparison, matrix: comparison };
  H.mockFetch(() => H.jsonReply(noteWire(NOTE, result)));
  const note = await notesApi.get(NOTE);
  expect(note.entries?.[0]?.typedResult?.claimBinding.claims).toEqual(
    expect.arrayContaining(
      reasons.map((exclusionReason) => expect.objectContaining({ exclusionReason }) as unknown),
    ),
  );
  render(<NoteEditorMode note={note} />);
  const card = within(screen.getByRole("region", { name: "Kept comparison" }));
  for (const reason of reasons) expect(card.getByText(reason)).toHaveClass("bg-pastel-amber-fill");
});

it("preserves independent POST /compare and optional notes wire contracts", async () => {
  const raw = { resultId: DIRECT, resultVersion: 1, comparison: matrix };
  H.mockFetch((input) => H.jsonReply(H.urlOf(input) === NOTES_LIST ? { available: false } : raw));
  const create = { target: basis, observations: rows };
  expect(await V2.createCohortComparison(SID, create)).toEqual(raw);
  expect(H.parseRequestBody(toPath(`${SESSION}/compare`)[0]?.[1])).toEqual(create);
  expect(await notesApi.listOptional()).toEqual({ available: false, notes: [] });
});

const pendingPayload = { state: "pending" } as const;
const legacyPayload = { memberCount: 6, values: [] };
const nonCompleted = [
  {
    kind: "comparison",
    variant: "pending",
    payload: pendingPayload,
    comparison: pendingPayload,
    matrix: null,
  },
  {
    kind: "comparison",
    variant: "legacy",
    payload: legacyPayload,
    comparison: legacyPayload,
    matrix: null,
  },
  { kind: "step_output", payload: { body: "Step-only output" } },
] as const;

it.each(nonCompleted)(
  "narrows $kind result (%#) out before rendering or keeping",
  async (shape) => {
    const detail: V2.TypedResultDetail = {
      ...resultHead,
      resultId: RID,
      messageId: MID,
      stepId: "W-J",
      ...shape,
    };
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return H.jsonReply(transcript());
        case RESULTS:
          return H.jsonReply({ results: [] });
        case DETAIL:
          return H.jsonReply(detail);
        case NOTES_LIST:
          return H.jsonReply({ notes: [] });
        default:
          return H.pendingResponse();
      }
    });
    expect(V2.isCompletedComparison(await V2.getSessionResult(SID, RID))).toBe(false);
    render(page());
    fireEvent.click(await screen.findByRole("button", { name: "Keep to note" }));
    await waitFor(() => {
      expect(toPath(DETAIL)).toHaveLength(2);
    });
    changeTab("Compare");
    expect(await screen.findByRole("heading", { name: "Issuer comparison" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Joint Cohort Synthesis" })).toBeNull();
    expect(writes()).toHaveLength(0);
  },
);

it("sends versioned structured Keep from a W-J transcript and updates the draft", async () => {
  const result = joint();
  const initial = noteWire(NOTE, result, { entries: [], text: "Initial draft." });
  const kept = noteWire(NOTE, result, { rev: 2 });
  let saved = false;
  H.mockFetch((input, init) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript());
      case RESULTS:
        return H.jsonReply({ results: [result] });
      case DETAIL:
        return H.jsonReply(result);
      case NOTES_LIST:
        return H.jsonReply({ notes: [saved ? kept : initial] });
      case notePath(NOTE):
        return H.jsonReply(saved ? kept : initial);
      case keepPath(NOTE):
        saved = true;
        return receipt(init, kept);
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  expect(await screen.findByDisplayValue("Initial draft.")).toBeVisible();
  changeTab("Ask");
  fireEvent.click(await screen.findByRole("button", { name: "Keep to note" }));
  expect(await screen.findByText("Answer kept.")).toBeVisible();
  expect(H.parseRequestBody(toPath(keepPath(NOTE))[0]?.[1])).toEqual({
    ...routePayload(result),
    operation_id: expect.any(String) as unknown,
    expected_rev: 1,
  });
  changeTab("Note");
  const entry = await screen.findByRole("region", { name: "Kept comparison" });
  expect(within(entry).getByText(answer)).toBeVisible();
});

it.each([
  [direct, "Keep to latest revision"],
  [direct, "Keep to a new note"],
  [joint(), "Keep to latest revision"],
  [joint(), "Keep to a new note"],
] as const)("preserves source identity after a conflict (%#)", async (result, action) => {
  const wire = noteWire(NOTE, result, { entries: [] });
  const detailPath = `${RESULTS}/${result.resultId}`;
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === keepPath(NOTE) && toPath(path).length === 1)
      return H.jsonReply(
        { error: "revision_conflict", current_rev: 5, current_text: "A newer edition." },
        409,
      );
    if (path === keepPath(NOTE) || path === `${NOTES}/keep`)
      return receipt(
        init,
        noteWire(path === keepPath(NOTE) ? NOTE : SUCCESSOR, result, { rev: 6 }),
      );
    if (path === SESSION)
      return H.jsonReply(result.variant === "joint" ? transcript() : H.makeSession());
    if (path === RESULTS) return H.jsonReply({ results: [result] });
    if (path === detailPath) return H.jsonReply(result);
    if (path === notePath(NOTE)) return H.jsonReply(wire);
    if (path === NOTES_LIST) return H.jsonReply({ notes: [wire] });
    return H.pendingResponse();
  });
  render(page(SID, NOTE));
  await screen.findByDisplayValue(wire.text);
  changeTab("Compare");
  fireEvent.click(await screen.findByRole("button", { name: "Keep to note" }));
  fireEvent.click(await screen.findByRole("button", { name: action }));
  expect(await screen.findByText("Answer kept.")).toBeVisible();
  const sent = writes().map(([, init]) => H.parseRequestBody(init));
  expect(sent).toEqual([
    { ...routePayload(result), operation_id: expect.any(String) as unknown, expected_rev: 1 },
    {
      ...routePayload(result),
      operation_id: expect.any(String) as unknown,
      ...(action === "Keep to latest revision" ? { expected_rev: 5 } : {}),
    },
  ]);
  expect((sent[0] as { operation_id: string }).operation_id).not.toBe(
    (sent[1] as { operation_id: string }).operation_id,
  );
});

it("deduplicates by result version and purges mixed receipts, conflict text and late work", async () => {
  const pending = H.makeDeferred();
  const ordinary = {
    operationId: "prose",
    sourceSessionId: SID,
    sourceMessageId: 40,
    text: "Unrelated passage",
    targetNoteId: NOTE,
    expectedRev: 1,
  };
  const stale = { ...ordinary, operationId: "stale", sourceMessageId: 41 };
  const late = { ...ordinary, operationId: "late", sourceMessageId: 42 };
  const queued = { ...ordinary, operationId: "queued", sourceMessageId: 43 };
  const v2 = { ...direct, resultVersion: 2 };
  H.mockFetch((_input, init) => {
    const { operation_id } = H.parseRequestBody(init) as { operation_id: string };
    if (operation_id === "late") return pending.promise;
    if (operation_id === "stale")
      return H.jsonReply(
        { error: "revision_conflict", current_rev: 5, current_text: "Protected stale text" },
        409,
      );
    return receipt(init, noteWire(NOTE, operation_id === "v2" ? v2 : direct));
  });

  await Queue.enqueueKeep({ ...source(direct, "v1"), targetNoteId: null }, true);
  await Queue.enqueueKeep({ ...source(v2, "v2"), targetNoteId: null }, true);
  expect(writes().map(([, init]) => H.parseRequestBody(init))).toEqual([
    { operation_id: "v1", ...routePayload(direct) },
    { operation_id: "v2", ...routePayload(v2) },
  ]);
  await Queue.enqueueKeep(ordinary, true);
  await Queue.enqueueKeep(stale, true);
  const inFlight = Queue.enqueueKeep(late, true);
  const inLane = Queue.enqueueKeep(queued, true);
  expect(Queue.getItems().map((item) => item.status)).toEqual([
    "completed",
    "completed",
    "completed",
    "stale",
    "pending",
    "pending",
  ]);
  Queue.clearKeepForResult(DIRECT);
  Queue.clearKeepForNote(NOTE);
  expect(Queue.getItems()).toEqual([]);
  pending.resolve(
    Response.json({ operation_id: "late", note: noteWire(NOTE, direct), replayed: false }),
  );
  await Promise.all([inFlight, inLane]);
  expect(writes()).toHaveLength(5);
  expect(Queue.getItems()).toEqual([]);
});

it.each(["result list", "note list", "Keep", "detail"] as const)(
  "revokes the note, joint transcript and in-flight detail when the %s reports removal first",
  async (signal) => {
    const result = joint(matrix);
    const wire = noteWire(NOTE, result);
    const detail = H.makeDeferred();
    const lateList = H.makeDeferred();
    const keep = H.makeDeferred();
    let revoked = false;
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return H.jsonReply(transcript(result));
        case RESULTS:
          return signal === "note list" && revoked
            ? lateList.promise
            : H.jsonReply({ results: signal === "result list" && revoked ? [] : [result] });
        case DETAIL:
          return detail.promise;
        case NOTES_LIST:
          return signal === "result list" && revoked
            ? lateList.promise
            : H.jsonReply({ notes: signal === "note list" && revoked ? [] : [wire] });
        case notePath(NOTE):
          return H.jsonReply(wire);
        case keepPath(NOTE):
          return keep.promise;
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE));
    expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
    changeTab("Ask");
    const messages = within(await screen.findByRole("list", { name: "Messages" }));
    expect(messages.getByText(answer)).toBeVisible();
    expect(messages.getByRole("button", { name: "Cited" })).toBeVisible();
    changeTab("Compare");
    const compare = within(await screen.findByRole("region", { name: "Issuer comparison" }));
    const summary = within(compare.getByRole("group", { name: "Cohort view" }));
    expect(summary.getByText("4.35x")).toBeVisible();
    fireEvent.click(compare.getByRole("button", { name: "Keep to note" }));
    fireEvent.click(compare.getByRole("button", { name: /Claim trace/ }));
    expect(await screen.findByRole("dialog")).toBeVisible();
    revoked = true;
    if (signal === "Keep") {
      await flush(() => {
        keep.resolve(Response.json({ error: "not_found" }, { status: 404 }));
      });
    } else if (signal === "detail") {
      await flush(() => {
        detail.resolve(Response.json({ error: "unavailable" }, { status: 404 }));
      });
    } else {
      await flush(() => {
        window.dispatchEvent(new Event("focus"));
      });
    }
    expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("4.35x")).toBeNull();
    await flush(() => {
      detail.resolve(Response.json(result));
      lateList.resolve(
        Response.json(signal === "note list" ? { results: [result] } : { notes: [wire] }),
      );
      if (signal !== "Keep") {
        const { operation_id } = H.parseRequestBody(toPath(keepPath(NOTE))[0]?.[1]) as {
          operation_id: string;
        };
        keep.resolve(Response.json({ operation_id, note: wire, replayed: false }));
      }
    });
    expect(screen.queryByText("Answer kept.")).toBeNull();
    changeTab("Ask");
    const refreshed = within(await screen.findByRole("list", { name: "Messages" }));
    expect(await refreshed.findByText("Unavailable")).toBeVisible();
    expect(refreshed.queryByText(answer)).toBeNull();
    expect(refreshed.queryByRole("button", { name: "Cited" })).toBeNull();
    changeTab("Note");
    expect(await screen.findByText("This note is unavailable.")).toBeVisible();
    expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
  },
);

it("revokes a draft and its comparison after an unrelated prose Keep 404", async () => {
  const draft = noteWire(NOTE, direct);
  const keep = H.makeDeferred();
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(H.makeSession({ messages: [proseMessage] }));
      case RESULTS:
        return H.jsonReply({ results: [direct] });
      case `${RESULTS}/${DIRECT}`:
        return H.jsonReply(direct);
      case NOTES_LIST:
        return H.jsonReply({ notes: [draft] });
      case notePath(NOTE):
        return H.jsonReply(draft);
      case keepPath(NOTE):
        return keep.promise;
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
  changeTab("Ask");
  fireEvent.click(await screen.findByRole("button", { name: "Keep to note" }));
  await waitFor(() => {
    expect(toPath(keepPath(NOTE))).toHaveLength(1);
  });
  expect(H.parseRequestBody(toPath(keepPath(NOTE))[0]?.[1])).toEqual({
    operation_id: expect.any(String) as unknown,
    source_session_id: SID,
    source_message_id: proseMessage.id,
    text: proseAnswer,
    expected_rev: draft.rev,
  });
  changeTab("Compare");
  const compare = within(await screen.findByRole("region", { name: "Issuer comparison" }));
  expect(compare.getByText("4.35x")).toBeVisible();
  expect(compare.getByText("Alder Foods")).toBeVisible();
  await flush(() => {
    keep.resolve(notFound());
  });
  expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
  expect(screen.queryByText("4.35x")).toBeNull();
  expect(screen.queryByText("Alder Foods")).toBeNull();
  changeTab("Note");
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
});

it("preserves an independent comparison and note when its queued Keep target is revoked", async () => {
  const retained = joint();
  const draft = noteWire(NOTE, retained);
  const independent = noteWire(SUCCESSOR, direct);
  const proseKeep = H.makeDeferred();
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(
          H.makeSession({ messages: [...transcript(retained).messages, proseMessage] }),
        );
      case RESULTS:
        return H.jsonReply({ results: [retained, direct] });
      case `${RESULTS}/${DIRECT}`:
        return H.jsonReply(direct);
      case NOTES_LIST:
        return H.jsonReply({ notes: [draft, independent] });
      case notePath(NOTE):
        return H.jsonReply(draft);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      case keepPath(NOTE):
        return proseKeep.promise;
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  const kept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(kept.getByText(answer)).toBeVisible();
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(independent.title)).toBeVisible();
  const proseTurn = (await screen.findByText(proseAnswer)).closest("article");
  if (!proseTurn) throw new Error("Missing prose turn");
  fireEvent.click(within(proseTurn).getByRole("button", { name: "Keep to note" }));
  await waitFor(() => {
    expect(toPath(keepPath(NOTE))).toHaveLength(1);
  });
  expect(H.parseRequestBody(toPath(keepPath(NOTE))[0]?.[1])).toMatchObject({
    source_message_id: proseMessage.id,
    text: proseAnswer,
  });

  changeTab("Compare");
  const compare = within(await screen.findByRole("region", { name: "Issuer comparison" }));
  fireEvent.click(compare.getByRole("button", { name: "Keep to note" }));
  const queued = Queue.getItems().find(
    (item) => item.status === "pending" && item.sourceResultId === DIRECT,
  );
  expect(queued).toMatchObject({ targetNoteId: NOTE });
  expect(toPath(keepPath(NOTE))).toHaveLength(1);

  await flush(() => {
    proseKeep.resolve(notFound());
  });
  expect(Queue.getItems().some((item) => item.operationId === queued?.operationId)).toBe(false);
  expect(toPath(keepPath(NOTE))).toHaveLength(1);
  changeTab("Note");
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  changeTab("Ask");
  const messages = within(await screen.findByRole("list", { name: "Messages" }));
  expect(messages.getAllByText("Unavailable")).toHaveLength(2);
  expect(messages.queryByText(answer)).toBeNull();
  const remountedSidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(remountedSidebar.queryByText(draft.title)).toBeNull();
  changeTab("Compare");
  expect(await screen.findByRole("region", { name: "Issuer comparison" })).toBeVisible();
  expect(screen.queryByRole("combobox", { name: "Comparison" })).toBeNull();
  rerender(page(SID, SUCCESSOR));
  const surviving = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(surviving.getByText("4.35x")).toBeVisible();
});

it("retains session A withholding when its first Keep refusal arrives in session B", async () => {
  const result = joint();
  const keep = H.makeDeferred();
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript());
      case `/connected/iq/sessions/${SECOND}`:
        return H.jsonReply(
          H.makeSession({ id: SECOND, messages: [H.makeMessage({ body: "Session B answer." })] }),
        );
      case RESULTS:
        return H.jsonReply({ results: [result] });
      case DETAIL:
        return H.jsonReply(result);
      case NOTES_LIST:
        return H.jsonReply({ notes: [] });
      case `${NOTES}/keep`:
        return keep.promise;
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page());
  expect(await screen.findByText(answer)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Keep to note" }));
  await waitFor(() => {
    expect(toPath(`${NOTES}/keep`)).toHaveLength(1);
  });
  rerender(page(SECOND));
  expect(await screen.findByText("Session B answer.")).toBeVisible();
  await flush(() => {
    keep.resolve(Response.json({ error: "not_found" }, { status: 404 }));
  });
  expect(screen.getByText("Session B answer.")).toBeVisible();
  rerender(page());
  const messages = within(await screen.findByRole("list", { name: "Messages" }));
  expect(await messages.findByText("Unavailable")).toBeVisible();
  expect(messages.queryByText(answer)).toBeNull();
  expect(messages.queryByRole("button", { name: "Cited" })).toBeNull();
  changeTab("Compare");
  expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
});

it.each(["draft", "published"] as const)(
  "shows a kept %s as read-only in a governed workspace with writes disabled",
  async (status) => {
    const result = joint(matrix);
    const wire = noteWire(NOTE, result, { status });
    const compareTool = {
      id: 5,
      messageId: MID,
      seqKey: "11:1",
      phase: "end" as const,
      outcome: "ok" as const,
      at: "2026-12-27T12:00:00Z",
      toolName: "compare_figures",
      comparison: {
        metric: "Legacy metric",
        median: "4.2",
        rows: [{ issuer: "Alder Foods", value: "4.2", display: "4.2x", flag: null }],
      },
    };
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return H.jsonReply({ ...transcript(), toolEvents: [compareTool] });
        case RESULTS:
          return H.jsonReply({ results: [] });
        case NOTES_LIST:
          return H.jsonReply({ notes: [wire] });
        case notePath(NOTE):
          return H.jsonReply(wire);
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE, false));
    expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
    expect(screen.queryByRole("button", { name: /save|publish|withdraw|revision/i })).toBeNull();
    changeTab("Ask");
    expect(await screen.findByText(answer)).toBeVisible();
    expect(screen.queryByRole("button", { name: /keep to note|add to note/i })).toBeNull();
    changeTab("Compare");
    expect(await screen.findByRole("columnheader", { name: "Legacy metric" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /promote to note/i })).toBeNull();
    expect(writes()).toEqual([]);
  },
);

it("adopts the multi-issuer successor and clears its editor on a conflict-recovery 404", async () => {
  const result = joint();
  const prior = noteWire(NOTE, result, { status: "published" });
  const successor = noteWire(SUCCESSOR, result, { supersedes_id: NOTE });
  const lateList = H.makeDeferred();
  let revised = false;
  let conflicting = false;
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === SESSION) return H.jsonReply(transcript());
    if (path === RESULTS) return H.jsonReply({ results: [result] });
    if (path === DETAIL) return H.jsonReply(result);
    if (path === NOTES_LIST) return revised ? lateList.promise : H.jsonReply({ notes: [prior] });
    if (path === NOTES && init?.method === "POST") {
      revised = true;
      return H.jsonReply(successor, 201);
    }
    if (path === notePath(NOTE)) return H.jsonReply(prior);
    if (path === notePath(SUCCESSOR) && init?.method === "PATCH") {
      if (conflicting) return H.jsonReply({ error: "revision_conflict" }, 409);
      const { text } = H.parseRequestBody(init) as { text: string };
      return H.jsonReply({ ...successor, rev: 2, text });
    }
    if (path === notePath(SUCCESSOR)) return conflicting ? notFound() : H.jsonReply(successor);
    return H.pendingResponse();
  });
  render(page(SID, NOTE));
  fireEvent.click(await screen.findByRole("button", { name: "Create new draft revision" }));
  const editor = await screen.findByRole("textbox", { name: "Note text" });
  expect(
    within(screen.getByRole("tabpanel", { name: "Note" })).getByText(namedNote(SUCCESSOR)),
  ).toBeVisible();
  expect(H.parseRequestBody(toPath(NOTES)[0]?.[1])).toEqual({
    title: prior.title,
    text: prior.text,
    mnpi_label: prior.mnpi_label,
    supersedes_id: NOTE,
  });
  expect(screen.getByRole("region", { name: "Kept comparison" })).toBeVisible();
  fireEvent.change(editor, { target: { value: "Successor analyst edit." } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  await waitFor(() => {
    expect(editor).not.toHaveAttribute("readonly");
  });
  expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
  expect(
    H.parseRequestBody(
      toPath(notePath(SUCCESSOR)).find(([, init]) => init?.method === "PATCH")?.[1],
    ),
  ).toMatchObject({ rev: 1, text: "Successor analyst edit." });
  conflicting = true;
  fireEvent.change(editor, { target: { value: "Uncommitted private edit." } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
  expect(screen.queryByText("Uncommitted private edit.")).toBeNull();
  expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
  await flush(() => {
    lateList.resolve(Response.json({ notes: [prior, successor] }));
  });
  changeTab("Published");
  expect(screen.queryByText(namedNote(NOTE))).toBeNull();
  expect(screen.queryByText(namedNote(SUCCESSOR))).toBeNull();
});

it("rejects an editor save that resolves after the refreshed list removed the note", async () => {
  const result = joint(matrix);
  const wire = noteWire(NOTE, result);
  const save = H.makeDeferred();
  let revoked = false;
  H.mockFetch((input, init) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript());
      case RESULTS:
        return H.jsonReply({ results: [result] });
      case DETAIL:
        return H.jsonReply(result);
      case NOTES_LIST:
        return H.jsonReply({ notes: revoked ? [] : [wire] });
      case notePath(NOTE):
        return init?.method === "PATCH" ? save.promise : H.jsonReply(wire);
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  const editor = await screen.findByRole("textbox", { name: "Note text" });
  fireEvent.change(editor, { target: { value: "Pending analyst edit." } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  await waitFor(() => {
    expect(writes()).toHaveLength(1);
  });
  revoked = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  await flush(() => {
    save.resolve(Response.json({ ...wire, rev: 2, text: "Pending analyst edit." }));
  });
  expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
  expect(screen.queryByDisplayValue("Pending analyst edit.")).toBeNull();
});

it.each(["settled", "in flight"])(
  "requires a focus refresh to revoke a URL-opened comparison note with the initial list %s",
  async (initialState) => {
    const wire = noteWire(NOTE, direct);
    const initial = H.makeDeferred();
    let refreshed = false;
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case NOTES_LIST:
          return refreshed ? H.jsonReply({ notes: [] }) : initial.promise;
        case notePath(NOTE):
          return H.jsonReply(wire);
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE));
    expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
    expect(toPath(NOTES_LIST)).toHaveLength(1);

    if (initialState === "settled") {
      await flush(() => {
        initial.resolve(Response.json({ notes: [] }));
      });
      expect(screen.getByRole("region", { name: "Kept comparison" })).toBeVisible();
    }

    refreshed = true;
    await flush(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(await screen.findByText("This note is unavailable.")).toBeVisible();
    if (initialState === "in flight") {
      await flush(() => {
        initial.resolve(Response.json({ notes: [wire] }));
      });
    }
    expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
  },
);

it("purges published notes from the view and sidebar on a filtered refresh", async () => {
  vi.stubGlobal("matchMedia", undefined);
  const result = joint();
  const published = noteWire(NOTE, result, { status: "published" });
  const lateResult = H.makeDeferred();
  let revoked = false;
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript());
      case RESULTS:
        return revoked ? lateResult.promise : H.jsonReply({ results: [result] });
      case NOTES_LIST:
        return H.jsonReply({ notes: revoked ? [] : [published] });
      default:
        return H.pendingResponse();
    }
  });
  render(page());
  changeTab("Published");
  const region = within(await screen.findByRole("region", { name: "Published notes" }));
  fireEvent.click(region.getByText(published.title));
  expect(region.getByText(published.text)).toBeVisible();
  revoked = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  expect(await region.findByText("No published notes")).toBeVisible();
  expect(screen.queryByText(published.title)).toBeNull();
  await flush(() => {
    lateResult.resolve(Response.json({ results: [result] }));
  });
  changeTab("Ask");
  const messages = within(await screen.findByRole("list", { name: "Messages" }));
  expect(await messages.findByText("Unavailable")).toBeVisible();
  expect(messages.queryByText(answer)).toBeNull();
});

it.each(["save", "publish", "withdraw", "revise"] as const)(
  "clears the affected editor edition and reports its identity on a %s 404",
  async (action) => {
    const published = action === "revise" || action === "withdraw";
    const wire = noteWire(NOTE, direct, { status: published ? "published" : "draft" });
    const unavailable = vi.fn();
    H.mockFetch(notFound);
    render(<NoteEditorMode note={wire} noteWritesEnabled onNoteUnavailable={unavailable} />);
    const actions = {
      save: { label: "Save draft", path: notePath(NOTE), method: "PATCH" },
      publish: { label: "Publish", path: `${notePath(NOTE)}/publish`, method: "POST" },
      withdraw: { label: "Withdraw", path: `${notePath(NOTE)}/withdraw`, method: "POST" },
      revise: { label: "Create new draft revision", path: NOTES, method: "POST" },
    };
    if (action === "save")
      fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), {
        target: { value: "Edit." },
      });
    const { label, path, method } = actions[action];
    const button = screen.getByRole("button", { name: label });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await screen.findByText("This note is unavailable.")).toHaveAttribute("role", "status");
    expect(writes().map(([url, init]) => [H.urlOf(url), init?.method])).toEqual([[path, method]]);
    expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
    expect(screen.queryByText(wire.title)).toBeNull();
    expect(unavailable).toHaveBeenCalledExactlyOnceWith(NOTE);
  },
);

it("notifies listeners of a retry's 404 with the source and keeps the refusal sanitized", async () => {
  const revocation = vi.fn();
  const unsubscribe = Queue.subscribeRevocations(revocation);
  let attempts = 0;
  H.mockFetch(() => {
    attempts += 1;
    return attempts === 1 ? H.jsonReply({ error: "retryable" }, 500) : notFound();
  });
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  await Queue.enqueueKeep(
    { ...source(joint(), "retry"), targetNoteId: NOTE, expectedRev: 1 },
    true,
  );
  expect(warn).toHaveBeenCalledTimes(1);
  await Queue.retryKeep("retry", true);
  expect(revocation).toHaveBeenCalledExactlyOnceWith({
    sessionId: SID,
    resultId: RID,
    messageId: MID,
    noteId: NOTE,
  });
  expect(Queue.getItems()).toEqual([
    {
      operationId: "retry",
      targetNoteId: NOTE,
      status: "refused",
      message: "This answer couldn’t be kept.",
    },
  ]);
  unsubscribe();
});

it.each(["comparison", "note"] as const)(
  "applies both independent refresh denials when the %s reply arrives first",
  async (first) => {
    const result = joint(matrix);
    const wire = noteWire(NOTE, direct);
    const results = H.makeDeferred();
    const notes = H.makeDeferred();
    let refreshing = false;
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return H.jsonReply(transcript(result));
        case RESULTS:
          return refreshing ? results.promise : H.jsonReply({ results: [result] });
        case DETAIL:
          return H.jsonReply(result);
        case NOTES_LIST:
          return refreshing ? notes.promise : H.jsonReply({ notes: [wire] });
        case notePath(NOTE):
          return H.jsonReply(wire);
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE));
    expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
    changeTab("Compare");
    expect(await screen.findByRole("region", { name: "Issuer comparison" })).toBeVisible();
    await flush(() => undefined);
    const resultRequests = toPath(RESULTS).length;
    const noteRequests = toPath(NOTES_LIST).length;
    expect(noteRequests).toBeGreaterThan(0);
    refreshing = true;
    await flush(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(toPath(RESULTS)).toHaveLength(resultRequests + 1);
    expect(toPath(NOTES_LIST)).toHaveLength(noteRequests + 1);
    const denyComparison = () => {
      results.resolve(Response.json({ results: [] }));
    };
    const denyNote = () => {
      notes.resolve(Response.json({ notes: [] }));
    };
    await flush(first === "comparison" ? denyComparison : denyNote);
    await flush(first === "comparison" ? denyNote : denyComparison);
    expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
    changeTab("Note");
    expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  },
);

function withheldTranscript() {
  return H.makeSession({
    messages: [
      H.makeMessage({
        id: MID,
        body: "Unavailable",
        withheld: true,
        typedResult: {
          schemaVersion: 1,
          resultId: RID,
          resultVersion: 1,
          messageId: MID,
          available: false,
          status: "unavailable",
        },
      }),
    ],
  });
}

it.each(["draft", "published"] as const)(
  "revokes an accepted %s omitted by the retry of an overtaken initial list",
  async (status) => {
    const firstList = H.makeDeferred();
    const detail = H.makeDeferred();
    const session = H.makeDeferred();
    const wire = noteWire(NOTE, direct, {
      status,
      ...(status === "published" && { entries: [] }),
    });
    let listStarted = false;
    vi.stubGlobal("matchMedia", undefined);
    H.mockFetch((input) => {
      switch (H.urlOf(input)) {
        case SESSION:
          return session.promise;
        case NOTES_LIST:
          if (listStarted) return H.jsonReply({ notes: [] });
          listStarted = true;
          return firstList.promise;
        case notePath(NOTE):
          return detail.promise;
        default:
          return H.pendingResponse();
      }
    });
    render(page(SID, NOTE));
    await waitFor(() => {
      expect(toPath(NOTES_LIST)).toHaveLength(1);
    });
    await flush(() => {
      detail.resolve(Response.json(wire));
    });
    if (status === "published") expect(await screen.findByText(wire.text)).toBeVisible();
    else expect(await screen.findByRole("region", { name: "Kept comparison" })).toBeVisible();
    await flush(() => {
      session.resolve(Response.json(withheldTranscript()));
    });
    await waitFor(() => {
      expect(toPath(SESSION).length).toBeGreaterThan(1);
    });
    await flush(() => {
      firstList.resolve(Response.json({ notes: [wire] }));
    });
    expect(await screen.findByText("This note is unavailable.")).toBeVisible();
    expect(toPath(NOTES_LIST)).toHaveLength(2);
    expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
  },
);

it("revokes a migrated draft from an unloaded session on replacement list omission", async () => {
  const firstList = H.makeDeferred();
  const detail = H.makeDeferred();
  const session = H.makeDeferred();
  const legacy = proseNote(NOTE);
  const wire = {
    ...legacy,
    entries: legacy.entries?.map((entry) => ({ ...entry, source_session_id: SECOND })),
  };
  let listStarted = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return session.promise;
      case NOTES_LIST:
        if (listStarted) return H.jsonReply({ notes: [] });
        listStarted = true;
        return firstList.promise;
      case notePath(NOTE):
        return detail.promise;
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  await waitFor(() => {
    expect(toPath(NOTES_LIST)).toHaveLength(1);
  });
  await flush(() => {
    detail.resolve(Response.json(wire));
  });
  expect(await screen.findByDisplayValue(wire.text)).toBeVisible();
  await flush(() => {
    session.resolve(Response.json(withheldTranscript()));
  });
  await waitFor(() => {
    expect(toPath(SESSION).length).toBeGreaterThan(1);
  });
  await flush(() => {
    firstList.resolve(Response.json({ notes: [wire] }));
  });
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(toPath(NOTES_LIST)).toHaveLength(2);
  expect(screen.queryByDisplayValue(wire.text)).toBeNull();
  expect(screen.queryByText(wire.text)).toBeNull();
});

function comparisonSiblingNotes() {
  const result = joint(matrix);
  const payload = { ...jointWithoutMatrix, answer: "The authorized cohort has room to refinance." };
  const sibling = {
    ...joint(),
    resultId: "d".repeat(32),
    messageId: MID + 1,
    payload,
    comparison: payload,
  };
  const note = noteWire(NOTE, result);
  const independent = noteWire(SUCCESSOR, sibling);
  const mixed = {
    ...note,
    entries: [
      ...(note.entries ?? []),
      ...(independent.entries ?? []).map((entry) => ({ ...entry, id: entry.id + 1 })),
    ],
  };
  return { result, sibling, mixed, independent };
}

it("keeps the sibling comparison and its note when a refreshed list revokes one result", async () => {
  const { result, sibling, mixed, independent } = comparisonSiblingNotes();
  const refreshedNotes = H.makeDeferred();
  let refreshing = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript(result));
      case RESULTS:
        return H.jsonReply({ results: refreshing ? [sibling] : [result, sibling] });
      case DETAIL:
        return H.jsonReply(result);
      case `${RESULTS}/${sibling.resultId}`:
        return H.jsonReply(sibling);
      case NOTES_LIST:
        return refreshing ? refreshedNotes.promise : H.jsonReply({ notes: [mixed, independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  expect(await screen.findByText(sibling.payload.answer)).toBeVisible();
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(mixed.title)).toBeVisible();
  expect(sidebar.getByText(independent.title)).toBeVisible();
  changeTab("Compare");
  const selector = await screen.findByRole("combobox", { name: "Comparison" });
  fireEvent.change(selector, { target: { value: result.resultId } });
  expect(await screen.findByRole("region", { name: "Issuer comparison" })).toBeVisible();

  refreshing = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  const comparison = within(await screen.findByRole("region", { name: "Joint Cohort Synthesis" }));
  expect(comparison.getByText(sibling.payload.answer)).toBeVisible();
  changeTab("Note");
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  await flush(() => {
    refreshedNotes.resolve(Response.json({ notes: [independent] }));
  });
  changeTab("Ask");
  expect(sidebar.getByText(independent.title)).toBeVisible();
  expect(sidebar.queryByText(mixed.title)).toBeNull();
  rerender(page(SID, SUCCESSOR));
  const kept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(kept.getByText(sibling.payload.answer)).toBeVisible();
});

it("keeps the sibling comparison and note when the mixed note is omitted first", async () => {
  const { result, sibling, mixed, independent } = comparisonSiblingNotes();
  const refreshedNotes = H.makeDeferred();
  const refreshedResults = H.makeDeferred();
  let refreshing = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript(result));
      case RESULTS:
        return refreshing
          ? refreshedResults.promise.then((response) => response.clone())
          : H.jsonReply({ results: [result, sibling] });
      case DETAIL:
        return H.jsonReply(result);
      case `${RESULTS}/${sibling.resultId}`:
        return H.jsonReply(sibling);
      case NOTES_LIST:
        return refreshing
          ? refreshedNotes.promise.then((response) => response.clone())
          : H.jsonReply({ notes: [mixed, independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  expect(await screen.findAllByRole("region", { name: "Kept comparison" })).toHaveLength(2);
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(mixed.title)).toBeVisible();
  expect(sidebar.getByText(independent.title)).toBeVisible();
  changeTab("Compare");
  const comparison = within(await screen.findByRole("region", { name: "Joint Cohort Synthesis" }));
  expect(comparison.getByText(sibling.payload.answer)).toBeVisible();

  refreshing = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  const resultRequests = toPath(RESULTS).length;
  await flush(() => {
    refreshedNotes.resolve(Response.json({ notes: [independent] }));
  });
  await waitFor(() => {
    expect(sidebar.queryByText(mixed.title)).toBeNull();
  });
  expect(screen.getByRole("option", { name: /Net leverage/ })).toBeInTheDocument();
  expect(comparison.getByText(sibling.payload.answer)).toBeVisible();
  await waitFor(() => {
    expect(toPath(RESULTS).length).toBeGreaterThan(resultRequests);
  });
  changeTab("Ask");
  const freshSidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(freshSidebar.queryByText(mixed.title)).toBeNull();
  expect(freshSidebar.getByText(independent.title)).toBeVisible();
  changeTab("Note");
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  rerender(page(SID, SUCCESSOR));
  const kept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(kept.getByText(sibling.payload.answer)).toBeVisible();

  await flush(() => {
    refreshedResults.resolve(Response.json({ results: [sibling] }));
  });
  expect(kept.getByText(sibling.payload.answer)).toBeVisible();
  changeTab("Ask");
  const chat = within(await screen.findByRole("list", { name: "Messages" }));
  expect(await chat.findByText("Unavailable")).toBeVisible();
  expect(chat.queryByText(answer)).toBeNull();
  const remountedSidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(remountedSidebar.queryByText(mixed.title)).toBeNull();
  expect(remountedSidebar.getByText(independent.title)).toBeVisible();
  changeTab("Note");
  const currentKept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(currentKept.getByText(sibling.payload.answer)).toBeVisible();
  changeTab("Compare");
  const currentComparison = within(
    await screen.findByRole("region", { name: "Joint Cohort Synthesis" }),
  );
  expect(currentComparison.getByText(sibling.payload.answer)).toBeVisible();
  expect(screen.queryByRole("option", { name: /Net leverage/ })).toBeNull();
});

it("withholds a mixed-note comparison before the initial results list settles", async () => {
  const { result, sibling, mixed, independent } = comparisonSiblingNotes();
  const refreshedNotes = H.makeDeferred();
  const recheck = H.makeDeferred();
  let refreshing = false;
  let reconciling = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript(result));
      case RESULTS:
        return reconciling
          ? recheck.promise.then((response) => response.clone())
          : H.pendingResponse();
      case `${RESULTS}/${sibling.resultId}`:
        return H.jsonReply(sibling);
      case NOTES_LIST:
        return refreshing ? refreshedNotes.promise : H.jsonReply({ notes: [mixed, independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  expect(await screen.findAllByRole("region", { name: "Kept comparison" })).toHaveLength(2);
  changeTab("Ask");
  const chat = within(await screen.findByRole("list", { name: "Messages" }));
  expect(chat.getByText(answer)).toBeVisible();
  expect(chat.getByRole("button", { name: "Cited" })).toBeVisible();
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(mixed.title)).toBeVisible();
  expect(sidebar.getByText(independent.title)).toBeVisible();
  expect(toPath(RESULTS).length).toBeGreaterThan(0);

  refreshing = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  const resultRequests = toPath(RESULTS).length;
  reconciling = true;
  await flush(() => {
    refreshedNotes.resolve(Response.json({ notes: [independent] }));
  });
  await waitFor(() => {
    expect(sidebar.queryByText(mixed.title)).toBeNull();
    expect(toPath(RESULTS).length).toBeGreaterThan(resultRequests);
  });
  await flush(() => {
    recheck.resolve(Response.json({ results: [sibling] }));
  });

  expect(await chat.findByText("Unavailable")).toBeVisible();
  expect(chat.queryByText(answer)).toBeNull();
  expect(chat.queryByRole("button", { name: "Cited" })).toBeNull();
  expect(sidebar.getByText(independent.title)).toBeVisible();
  changeTab("Compare");
  const comparison = within(await screen.findByRole("region", { name: "Joint Cohort Synthesis" }));
  expect(comparison.getByText(sibling.payload.answer)).toBeVisible();
  rerender(page(SID, SUCCESSOR));
  const kept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(kept.getByText(sibling.payload.answer)).toBeVisible();
});

it("rechecks an inactive session linked to an omitted mixed note", async () => {
  const { result, sibling, mixed, independent } = comparisonSiblingNotes();
  const secondAnswer = "Session B answer.";
  let omitted = false;
  let reopened = false;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(transcript(result));
      case `/connected/iq/sessions/${SECOND}`:
        return H.jsonReply(
          H.makeSession({ id: SECOND, messages: [H.makeMessage({ body: secondAnswer })] }),
        );
      case RESULTS:
        if (reopened) return H.pendingResponse();
        return H.jsonReply({ results: omitted ? [sibling] : [result, sibling] });
      case `${RESULTS}/${sibling.resultId}`:
        return H.jsonReply(sibling);
      case NOTES_LIST:
        return H.jsonReply({ notes: omitted ? [independent] : [mixed, independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page(SID, NOTE));
  changeTab("Compare");
  expect(await screen.findByRole("combobox", { name: "Comparison" })).toBeVisible();
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(mixed.title)).toBeVisible();
  rerender(page(SECOND, NOTE));
  changeTab("Ask");
  expect(await screen.findByText(secondAnswer)).toBeVisible();
  const freshSidebar = within(await screen.findByRole("list", { name: "Research notes" }));

  const resultRequests = toPath(RESULTS).length;
  omitted = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  await waitFor(() => {
    expect(freshSidebar.queryByText(mixed.title)).toBeNull();
    expect(toPath(RESULTS)).toHaveLength(resultRequests + 1);
  });
  expect(freshSidebar.getByText(independent.title)).toBeVisible();

  reopened = true;
  rerender(page(SID, NOTE));
  changeTab("Ask");
  const chat = within(await screen.findByRole("list", { name: "Messages" }));
  expect(await chat.findByText("Unavailable")).toBeVisible();
  expect(chat.queryByText(answer)).toBeNull();
  changeTab("Compare");
  const comparison = within(await screen.findByRole("region", { name: "Joint Cohort Synthesis" }));
  expect(comparison.getByText(sibling.payload.answer)).toBeVisible();
  expect(screen.queryByRole("combobox", { name: "Comparison" })).toBeNull();
});

it("rejects a reopened note linked to a withheld result and preserves its sibling", async () => {
  const { sibling, mixed, independent } = comparisonSiblingNotes();
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(withheldTranscript());
      case RESULTS:
        return H.jsonReply({ results: [sibling] });
      case `${RESULTS}/${sibling.resultId}`:
        return H.jsonReply(sibling);
      case NOTES_LIST:
        return H.jsonReply({ notes: [independent] });
      case notePath(NOTE):
        return H.jsonReply(mixed);
      case notePath(SUCCESSOR):
        return H.jsonReply(independent);
      default:
        return H.pendingResponse();
    }
  });
  const { rerender } = render(page());
  changeTab("Compare");
  expect(await screen.findByText(sibling.payload.answer)).toBeVisible();
  changeTab("Ask");
  const sidebar = within(await screen.findByRole("list", { name: "Research notes" }));
  expect(sidebar.getByText(independent.title)).toBeVisible();
  rerender(page(SID, NOTE));
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(toPath(notePath(NOTE))).toHaveLength(1);
  changeTab("Ask");
  expect(
    within(await screen.findByRole("list", { name: "Research notes" })).getByText(
      independent.title,
    ),
  ).toBeVisible();
  rerender(page(SID, SUCCESSOR));
  const kept = within(await screen.findByRole("region", { name: "Kept comparison" }));
  expect(kept.getByText(sibling.payload.answer)).toBeVisible();
});

it("reloads an initial notes list overtaken by session withholding", async () => {
  const initialNotes = H.makeDeferred();
  const session = H.makeDeferred();
  const published = noteWire(NOTE, direct, { status: "published", entries: [] });
  let notesRequests = 0;
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return session.promise;
      case RESULTS:
        return H.jsonReply({ results: [] });
      case NOTES_LIST:
        notesRequests += 1;
        return notesRequests === 1 ? initialNotes.promise : H.jsonReply({ notes: [published] });
      default:
        return H.pendingResponse();
    }
  });
  render(page());
  changeTab("Published");
  await waitFor(() => {
    expect(notesRequests).toBe(1);
  });
  await flush(() => {
    session.resolve(Response.json(withheldTranscript()));
  });
  await flush(() => {
    initialNotes.resolve(Response.json({ notes: [published] }));
  });
  const region = within(await screen.findByRole("region", { name: "Published notes" }));
  expect(await region.findByText(published.title)).toBeVisible();
  changeTab("Ask");
  const filters = within(screen.getByRole("group", { name: "Research note filters" }));
  fireEvent.click(filters.getByRole("button", { name: /Published/ }));
  expect(
    within(screen.getByRole("list", { name: "Research notes" })).getByText(published.title),
  ).toBeVisible();
  expect(notesRequests).toBeGreaterThan(1);
});

it("rejects a delayed note whose previously unknown comparison is withheld by the event poll", async () => {
  const note = H.makeDeferred();
  const poll = H.makeDeferred();
  const wire = noteWire(NOTE, joint(matrix));
  const events = `${SESSION}/events?after=1&`;
  let withheld = false;
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    switch (path) {
      case SESSION:
        return H.jsonReply(withheld ? withheldTranscript() : transcript());
      case RESULTS:
        return H.jsonReply({ results: [] });
      case NOTES_LIST:
        return H.jsonReply({ notes: [] });
      case notePath(NOTE):
        return note.promise;
      default:
        return path.startsWith(events) ? poll.promise : H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  changeTab("Ask");
  await waitFor(() => {
    expect(toPath(notePath(NOTE))).toHaveLength(1);
    expect(vi.mocked(fetch).mock.calls.some(([url]) => H.urlOf(url).startsWith(events))).toBe(true);
  });
  changeTab("Note");
  withheld = true;
  await flush(() => {
    poll.resolve(
      Response.json({
        events: [],
        lastSeq: 2,
        more: false,
        withheldResultIds: [RID],
        withheldMessageIds: [MID],
      }),
    );
  });
  await flush(() => {
    note.resolve(Response.json(wire));
  });
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Kept comparison" })).toBeNull();
});

it("removes independently created notes sharing the comparison of a refused save", async () => {
  const draft = noteWire(NOTE, direct);
  const published = noteWire(SUCCESSOR, direct, { status: "published" });
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input, init) => {
    switch (H.urlOf(input)) {
      case NOTES_LIST:
        return H.jsonReply({ notes: [draft, published] });
      case notePath(NOTE):
        return init?.method === "PATCH" ? notFound() : H.jsonReply(draft);
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  changeTab("Published");
  const region = within(await screen.findByRole("region", { name: "Published notes" }));
  expect(await region.findByText(published.title)).toBeVisible();
  changeTab("Ask");
  const filters = within(screen.getByRole("group", { name: "Research note filters" }));
  expect(
    within(screen.getByRole("list", { name: "Research notes" })).getByText(draft.title),
  ).toBeVisible();
  fireEvent.click(filters.getByRole("button", { name: /Published/ }));
  expect(
    within(screen.getByRole("list", { name: "Research notes" })).getByText(published.title),
  ).toBeVisible();
  changeTab("Note");
  fireEvent.change(await screen.findByRole("textbox", { name: "Note text" }), {
    target: { value: "Draft edit." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  changeTab("Published");
  expect(await region.findByText("No published notes")).toBeVisible();
  changeTab("Ask");
  expect(screen.queryByText(published.title)).toBeNull();
  expect(screen.queryByText(draft.title)).toBeNull();
  expect(screen.queryByRole("list", { name: "Research notes" })).toBeNull();
});

it("reauthorizes a URL-opened published note with no visible entries on focus", async () => {
  const published = noteWire(NOTE, direct, { status: "published", entries: [] });
  let revoked = false;
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case NOTES_LIST:
        return H.jsonReply({ notes: revoked ? [] : [published] });
      case notePath(NOTE):
        return H.jsonReply(published);
      default:
        return H.pendingResponse();
    }
  });
  render(page(SID, NOTE));
  expect(await screen.findByText(published.text)).toBeVisible();
  expect(screen.queryByRole("group", { name: "Research note filters" })).toBeNull();
  await waitFor(() => {
    expect(toPath(NOTES_LIST)).toHaveLength(1);
  });
  revoked = true;
  await flush(() => {
    window.dispatchEvent(new Event("focus"));
  });
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(screen.queryByText(published.text)).toBeNull();
});

it("reports the affected note when a save refuses access after the editor unmounts", async () => {
  const save = H.makeDeferred();
  const unavailable = vi.fn();
  H.mockFetch(() => save.promise);
  const { unmount } = render(
    <NoteEditorMode
      note={noteWire(NOTE, direct)}
      noteWritesEnabled
      onNoteUnavailable={unavailable}
    />,
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), {
    target: { value: "Pending edit." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  expect(writes()).toHaveLength(1);
  unmount();
  await flush(() => {
    save.resolve(Response.json({ error: "not_found" }, { status: 404 }));
  });
  expect(unavailable).toHaveBeenCalledExactlyOnceWith(NOTE);
});

it("shows a neutral unavailable comparison on a cold start with a withheld result", async () => {
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(withheldTranscript());
      case RESULTS:
        return H.jsonReply({ results: [] });
      default:
        return H.pendingResponse();
    }
  });
  render(page());
  changeTab("Compare");
  expect(await screen.findByText("This comparison is unavailable.")).toBeVisible();
  expect(screen.queryByText(/held for a later wave/)).toBeNull();
});

it("shows a comparison request error and retries to the authorized empty state", async () => {
  let fail = true;
  H.mockFetch((input) => {
    switch (H.urlOf(input)) {
      case SESSION:
        return H.jsonReply(H.makeSession());
      case RESULTS:
        return fail ? H.jsonReply({ error: "internal_error" }, 500) : H.jsonReply({ results: [] });
      default:
        return H.pendingResponse();
    }
  });
  render(page());
  changeTab("Compare");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The issuer comparison could not be loaded.",
  );
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No comparisons in this session yet.")).toBeVisible();
  expect(screen.queryByText(/held for a later wave/)).toBeNull();
});

// Captured HTTP bodies from the Python backend. Whitespace is compacted.
const backend = JSON.parse(String.raw`{
  "directDetail": {"available":true,"chainId":null,"comparison":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"kind":"comparison","matrix":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"messageId":null,"payload":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"requiresFreshDecision":false,"resultId":"858acc5ffc494213aa664603be49fc48","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"digest":"082763f832db0a4a926b776278528bb4bba534c8ebb9aa95c318fc45d5479beb","folder":"A1","issuerKey":"id:iss-a","label":"public"},{"digest":"ae0095c3197f7025227c8945a5f0a27940f5cd4757267b6e02ca54bdb1853cc3","folder":"B1","issuerKey":"id:iss-b","label":"public"},{"digest":"9492393e03a9533b58651969b0addbecd7fb1d081428493ad38b39138d2960e1","folder":"C1","issuerKey":"id:iss-c","label":"public"},{"digest":"d26e3fcc61102eb81649bcbcf938ae3e59942895dbf21b187c2c9929f90c9c26","folder":"D1","issuerKey":"id:iss-d","label":"public"},{"digest":"c9bfcfbe4d0cc6dfa3348a338c3d4e3db6f2b9180c74f41194285d179e3642b9","folder":"E1","issuerKey":"id:iss-e","label":"public"},{"digest":"3c5cf454008bae89dcd91598f54eaa8b2fadfdf926cabb29c52c4b632c353a16","folder":"F1","issuerKey":"id:iss-f","label":"public"}],"stepId":null,"variant":"direct"},
  "directNote": {"author_id":4,"entries":[{"author_id":4,"body":"Cohort comparison (858acc5ffc494213aa664603be49fc48, v1).","created_at":"2026-12-27T14:43:49.244968+00:00","id":1,"source_label":"public","source_message_id":null,"source_session_id":"6aa372740dab4acfb2c889d822474b28","typed_result":{"claimBinding":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"claims":[{"display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-a","issuerName":"A","sourceRef":"source-A","value":"4.2"},{"display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-b","issuerName":"B","sourceRef":"source-B","value":"3.8"},{"display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-c","issuerName":"C","sourceRef":"source-C","value":"4.5"},{"display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-d","issuerName":"D","sourceRef":"source-D","value":"5.1"},{"display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"issuerId":"id:iss-e","issuerName":"E","sourceRef":"source-E","value":null},{"display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","issuerId":"id:iss-f","issuerName":"F","sourceRef":"source-F","value":"3.6"}],"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"kind":"comparison","order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"resultId":"858acc5ffc494213aa664603be49fc48","resultVersion":1,"rowCount":6,"sourcePins":[{"digest":"082763f832db0a4a926b776278528bb4bba534c8ebb9aa95c318fc45d5479beb","folder":"A1","issuerKey":"id:iss-a","label":"public"},{"digest":"ae0095c3197f7025227c8945a5f0a27940f5cd4757267b6e02ca54bdb1853cc3","folder":"B1","issuerKey":"id:iss-b","label":"public"},{"digest":"9492393e03a9533b58651969b0addbecd7fb1d081428493ad38b39138d2960e1","folder":"C1","issuerKey":"id:iss-c","label":"public"},{"digest":"d26e3fcc61102eb81649bcbcf938ae3e59942895dbf21b187c2c9929f90c9c26","folder":"D1","issuerKey":"id:iss-d","label":"public"},{"digest":"c9bfcfbe4d0cc6dfa3348a338c3d4e3db6f2b9180c74f41194285d179e3642b9","folder":"E1","issuerKey":"id:iss-e","label":"public"},{"digest":"3c5cf454008bae89dcd91598f54eaa8b2fadfdf926cabb29c52c4b632c353a16","folder":"F1","issuerKey":"id:iss-f","label":"public"}],"stepId":null,"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null},"variant":"direct"},"kind":"comparison","resultId":"858acc5ffc494213aa664603be49fc48","resultVersion":1,"sourcePins":[{"digest":"082763f832db0a4a926b776278528bb4bba534c8ebb9aa95c318fc45d5479beb","folder":"A1","issuerKey":"id:iss-a","label":"public"},{"digest":"ae0095c3197f7025227c8945a5f0a27940f5cd4757267b6e02ca54bdb1853cc3","folder":"B1","issuerKey":"id:iss-b","label":"public"},{"digest":"9492393e03a9533b58651969b0addbecd7fb1d081428493ad38b39138d2960e1","folder":"C1","issuerKey":"id:iss-c","label":"public"},{"digest":"d26e3fcc61102eb81649bcbcf938ae3e59942895dbf21b187c2c9929f90c9c26","folder":"D1","issuerKey":"id:iss-d","label":"public"},{"digest":"c9bfcfbe4d0cc6dfa3348a338c3d4e3db6f2b9180c74f41194285d179e3642b9","folder":"E1","issuerKey":"id:iss-e","label":"public"},{"digest":"3c5cf454008bae89dcd91598f54eaa8b2fadfdf926cabb29c52c4b632c353a16","folder":"F1","issuerKey":"id:iss-f","label":"public"}],"stepId":null,"structured":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"variant":"direct"},"verification_state":"unchecked"}],"id":1,"issuer_id":null,"mnpi_label":"private","rev":1,"session_id":null,"snapshot_html_sha256":null,"snapshot_revision_id":null,"status":"draft","supersedes_id":null,"text":"Cohort comparison (858acc5ffc494213aa664603be49fc48, v1).","title":"Research note"},
  "jointMatrixDetail": {"available":true,"chainId":null,"comparison":{"answer":"Alder sits near the cohort median.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"orderOfNames":"neutral","parentResults":[{"answer":"Alder 4.2x","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"leverage"}]},"kind":"comparison","matrix":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"messageId":2,"payload":{"answer":"Alder sits near the cohort median.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"orderOfNames":"neutral","parentResults":[{"answer":"Alder 4.2x","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"leverage"}]},"requiresFreshDecision":false,"resultId":"ccfe37ce99c642e387b3f3cef944f784","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","variant":"joint"},
  "jointMatrixNote": {"author_id":4,"entries":[{"author_id":4,"body":"Joint cohort synthesis (ccfe37ce99c642e387b3f3cef944f784, v1).","created_at":"2026-12-27T14:43:49.329762+00:00","id":2,"source_label":"public","source_message_id":2,"source_session_id":"6aa372740dab4acfb2c889d822474b28","typed_result":{"claimBinding":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"claims":[{"display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-a","issuerName":"A","sourceRef":"source-A","value":"4.2"},{"display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-b","issuerName":"B","sourceRef":"source-B","value":"3.8"},{"display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-c","issuerName":"C","sourceRef":"source-C","value":"4.5"},{"display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"issuerId":"id:iss-d","issuerName":"D","sourceRef":"source-D","value":"5.1"},{"display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"issuerId":"id:iss-e","issuerName":"E","sourceRef":"source-E","value":null},{"display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","issuerId":"id:iss-f","issuerName":"F","sourceRef":"source-F","value":"3.6"}],"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"kind":"comparison","order":"neutral","orderOfNames":"neutral","parentResults":[{"answer":"Alder 4.2x","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"leverage"}],"peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"resultId":"ccfe37ce99c642e387b3f3cef944f784","resultVersion":1,"rowCount":6,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null},"variant":"joint"},"kind":"comparison","resultId":"ccfe37ce99c642e387b3f3cef944f784","resultVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","structured":{"answer":"Alder sits near the cohort median.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":{"basis":{"currency":"USD","definition":"net","expectedInstruments":{"id:iss-a":"syn-0417-tla","id:iss-b":"syn-0102-tl","id:iss-c":"syn-0233-tl","id:iss-d":"syn-0288-tl","id:iss-e":"syn-0351-tl","id:iss-f":"syn-0529-tl"},"instrumentScope":"first_lien_term_loan","metric":"Net Leverage","period":"LTM 2026-09-30","quantityFamily":"ratio","scale":null,"subjectIssuerId":"id:iss-a","unit":"x"},"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"order":"neutral","peersOnly":{"includedCount":3,"median":"4.5","withheld":false,"withheldReason":null},"rows":[{"currency":"USD","definition":"net","display":"4.2x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0417-tla","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-a","issuerName":"A","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-A","unit":"x","value":"4.2"},{"currency":"USD","definition":"net","display":"3.8x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0102-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-b","issuerName":"B","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-B","unit":"x","value":"3.8"},{"currency":"EUR","definition":"net","display":"4.5x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0233-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-c","issuerName":"C","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-C","unit":"x","value":"4.5"},{"currency":"USD","definition":"net","display":"5.1x","eligible":true,"exclusionReason":null,"flag":null,"instrumentId":"syn-0288-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-d","issuerName":"D","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-D","unit":"x","value":"5.1"},{"currency":"USD","definition":"net","display":"Not recorded","eligible":false,"exclusionReason":"Not recorded","flag":null,"instrumentId":"syn-0351-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-e","issuerName":"E","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-E","unit":"x","value":null},{"currency":"USD","definition":"gross","display":"3.6x","eligible":false,"exclusionReason":"Definition mismatch","flag":"Definition mismatch","instrumentId":"syn-0529-tl","instrumentScope":"first_lien_term_loan","issuerId":"id:iss-f","issuerName":"F","metric":"Net Leverage","period":"LTM 2026-09-30","scale":null,"sourceRef":"source-F","unit":"x","value":"3.6"}],"subjectIncluded":{"includedCount":4,"median":"4.35","withheld":false,"withheldReason":null}},"orderOfNames":"neutral","parentResults":[{"answer":"Alder 4.2x","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"leverage"}]},"variant":"joint"},"verification_state":"unchecked"}],"id":2,"issuer_id":null,"mnpi_label":"private","rev":1,"session_id":null,"snapshot_html_sha256":null,"snapshot_revision_id":null,"status":"draft","supersedes_id":null,"text":"Joint cohort synthesis (ccfe37ce99c642e387b3f3cef944f784, v1).","title":"Research note"},
  "jointTextDetail": {"available":true,"chainId":null,"comparison":{"answer":"Covenant headroom holds across the six-issuer cohort.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":null,"orderOfNames":"neutral","parentResults":[{"answer":"Headroom intact","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"covenants"}]},"kind":"comparison","matrix":null,"messageId":2,"payload":{"answer":"Covenant headroom holds across the six-issuer cohort.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":null,"orderOfNames":"neutral","parentResults":[{"answer":"Headroom intact","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"covenants"}]},"requiresFreshDecision":false,"resultId":"b2ba4673e5ea4bdcadf30d5250e0f6a6","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","variant":"joint"},
  "jointTextNote": {"author_id":4,"entries":[{"author_id":4,"body":"Joint cohort synthesis (b2ba4673e5ea4bdcadf30d5250e0f6a6, v1).","created_at":"2026-12-27T14:43:49.347860+00:00","id":3,"source_label":"public","source_message_id":2,"source_session_id":"6aa372740dab4acfb2c889d822474b28","typed_result":{"claimBinding":{"basis":null,"claims":[],"cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"kind":"comparison","order":"neutral","orderOfNames":"neutral","parentResults":[{"answer":"Headroom intact","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"covenants"}],"peersOnly":null,"resultId":"b2ba4673e5ea4bdcadf30d5250e0f6a6","resultVersion":1,"rowCount":0,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","subjectIncluded":null,"variant":"joint"},"kind":"comparison","resultId":"b2ba4673e5ea4bdcadf30d5250e0f6a6","resultVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","structured":{"answer":"Covenant headroom holds across the six-issuer cohort.","cohortMembers":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"comparison":null,"orderOfNames":"neutral","parentResults":[{"answer":"Headroom intact","resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"stepId":"W-1","topicKey":"covenants"}]},"variant":"joint"},"verification_state":"unchecked"}],"id":3,"issuer_id":null,"mnpi_label":"private","rev":1,"session_id":null,"snapshot_html_sha256":null,"snapshot_revision_id":null,"status":"draft","supersedes_id":null,"text":"Joint cohort synthesis (b2ba4673e5ea4bdcadf30d5250e0f6a6, v1).","title":"Research note"},
  "pendingDetail": {"available":true,"chainId":null,"comparison":{"state":"pending"},"kind":"comparison","matrix":null,"messageId":2,"payload":{"state":"pending"},"requiresFreshDecision":false,"resultId":"7aa966820a074f738c47581cd7409855","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":"W-J","variant":"pending"},
  "pendingExport404": {"error":"unavailable","message":"Unavailable."},
  "legacyDetail": {"available":true,"chainId":null,"comparison":{"memberCount":6,"members":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"values":[4.2,3.8,4.5,5.1,null,3.6]},"kind":"comparison","matrix":null,"messageId":2,"payload":{"memberCount":6,"members":["id:iss-a","id:iss-b","id:iss-c","id:iss-d","id:iss-e","id:iss-f"],"values":[4.2,3.8,4.5,5.1,null,3.6]},"requiresFreshDecision":false,"resultId":"6b0a773198fc4e11bd25624a0e365f17","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"},{"issuerKey":"id:iss-b"},{"issuerKey":"id:iss-c"},{"issuerKey":"id:iss-d"},{"issuerKey":"id:iss-e"},{"issuerKey":"id:iss-f"}],"stepId":null,"variant":"legacy"},
  "stepOutputDetail": {"available":true,"chainId":null,"kind":"step_output","messageId":2,"payload":{"summary":"Parent step output."},"requiresFreshDecision":false,"resultId":"a3adc6965aad41b88652688bfb50d8e6","resultVersion":1,"reviewReason":null,"reviewState":"current","schemaVersion":1,"sourcePins":[{"issuerKey":"id:iss-a"}],"stepId":"W-1"}
}`) as {
  directDetail: V2.TypedResultDetail;
  directNote: Note;
  jointMatrixDetail: V2.TypedResultDetail;
  jointMatrixNote: Note;
  jointTextDetail: V2.TypedResultDetail;
  jointTextNote: Note;
  pendingDetail: V2.TypedResultDetail;
  pendingExport404: Record<string, string>;
  legacyDetail: V2.TypedResultDetail;
  stepOutputDetail: V2.TypedResultDetail;
};

it.each([
  [backend.directDetail, backend.directNote],
  [backend.jointMatrixDetail, backend.jointMatrixNote],
  [backend.jointTextDetail, backend.jointTextNote],
] as const)(
  "reopens a captured result and its exact saved attachment (%#)",
  async (detail, wire) => {
    const expected = wire.entries?.[0]?.typed_result;
    expect(expected).toBeDefined();
    H.mockFetch((input, init) => {
      const path = H.urlOf(input);
      if (path.startsWith(`${RESULTS}/`)) return H.jsonReply(detail);
      if (path === `${NOTES}/keep`) return receipt(init, wire);
      return H.jsonReply(wire);
    });
    const result = await V2.getSessionResult(SID, detail.resultId);
    expect(result).toEqual(detail);
    if (!V2.isCompletedComparison(result)) throw new Error("Expected a completed comparison");
    expect(await V2.exportSessionResult(SID, result.resultId)).toEqual(detail);
    const kept = await notesApi.keepToNewNote(source(result));
    const reloaded = await notesApi.get(wire.id);
    for (const entry of [kept.entries[0], kept.note.entries?.[0], reloaded.entries?.[0]]) {
      expect(entry?.typedResult).toEqual(expected);
      expect(entry?.typed_result).toEqual(expected);
    }
    expect(expected?.structured).toEqual(result.payload);
    expect(expected?.sourcePins).toEqual(result.sourcePins);

    render(<NoteEditorMode note={reloaded} issuerNames={{ "id:iss-a": "Alder Foods" }} />);
    const keptComparison = screen.getByRole("region", { name: "Kept comparison" });
    const card = within(keptComparison);
    expect(keptComparison).not.toHaveTextContent(
      new RegExp(`${result.resultId.slice(0, 8)}|\\bv1\\b`),
    );
    if (result.matrix) {
      expect(card.getAllByRole("rowheader")).toHaveLength(6);
      const summaries = within(card.getByRole("group", { name: "Cohort view" }));
      expect(summaries.getByText("4.35x")).toBeVisible();
      expect(summaries.getByText("4.5x")).toBeVisible();
      expect(summaries.getByText("computed · 4 eligible")).toBeVisible();
      expect(summaries.getByText("computed · 3 eligible")).toBeVisible();
      expect(card.getByRole("heading", { name: "Net Leverage" })).toBeVisible();
      expect(card.queryByText(/USD/)).toBeNull();
      const missing = within(card.getByRole("row", { name: /^E / }));
      expect(missing.getByRole("cell", { name: "Not recorded" })).toBeVisible();
      expect(missing.getByRole("cell", { name: "Excluded" })).toBeVisible();
    } else {
      expect(card.getByText(result.payload.answer)).toBeVisible();
      expect(card.getByText(/Alder Foods · Issuer B/u)).toBeVisible();
      fireEvent.click(card.getByText("Parent analyses"));
      expect(card.getByText("Headroom intact")).toBeVisible();
      expect(card.queryByText(/id:iss-|W-1/u)).toBeNull();
    }
    fireEvent.click(card.getByRole("button", { name: "Claim trace" }));
    const trace = within(await screen.findByRole("dialog", { name: "Comparison evidence" }));
    expect(trace.getByText(`${result.resultId} · v1`)).toBeVisible();
    const pins = within(trace.getByRole("table", { name: "Source pins" }));
    expect(pins.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Issuer",
      "Run",
      "Digest",
    ]);
    if (result.variant === "joint")
      expect(trace.getByRole("list", { name: "Parent result references" })).toHaveTextContent(
        "W-1",
      );
  },
);

it.each([backend.pendingDetail, backend.legacyDetail, backend.stepOutputDetail])(
  "preserves captured detail $resultId and excludes it from the completed comparison type",
  async (detail) => {
    H.mockFetch(() => H.jsonReply(detail));
    const result = await V2.getSessionResult(SID, detail.resultId);
    expect(result).toEqual(detail);
    expect(V2.isCompletedComparison(result)).toBe(false);
  },
);

it("preserves the captured pending export refusal", async () => {
  H.mockFetch(() => H.jsonReply(backend.pendingExport404, 404));
  await expect(V2.exportSessionResult(SID, backend.pendingDetail.resultId)).rejects.toMatchObject({
    status: 404,
    ...backend.pendingExport404,
  });
});
