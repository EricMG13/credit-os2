import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { notesApi, type Note, type TypedResultAttachmentWire } from "../connected/api/notesApi";
import { IqChat } from "./IqChat";
import * as V2 from "./apiV2";
import * as H from "./iqTestHelpers";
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
const jointWithoutMatrix: V2.JointComparisonPayload = {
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
};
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
      expect(card.getByText("4.35")).toBeVisible();
      expect(card.getByText("4.5")).toBeVisible();
      expect(card.getByText("4 eligible")).toBeVisible();
      expect(card.getByText("3 eligible")).toBeVisible();
      expect(card.getByText("Definition mismatch")).toBeVisible();
    } else {
      expect(card.getByText(answer)).toBeVisible();
      expect(card.getByText(jointWithoutMatrix.orderOfNames.text)).toBeVisible();
      fireEvent.click(card.getByText("Parent analyses"));
      expect(card.getByText("Retained evidence for Alder Foods.")).toBeVisible();
    }
    fireEvent.click(card.getByRole("button", { name: /v1 · Claim trace/ }));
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

