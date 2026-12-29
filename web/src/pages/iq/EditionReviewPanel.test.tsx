import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  loadPendingPublish,
  notesApi,
  savePendingPublish,
  type DocPinsReply,
  type NoteReviewsResponse,
  type ReviewEvent,
} from "../connected/api/notesApi";
import { DocumentBasisSelector, EditionReviewPanel } from "./modes/EditionReviewPanel";

const OPERATION = "00000000-0000-4000-8000-000000000025";
const FALLBACK =
  "No external live market feeds configured — use What changed for manual comparison.";
const ROOT = "/connected/iq/notes/25";
const PRELIMINARY = "/report/ACME#evidence/sources/-/file-0";
const EXECUTED = "/report/ACME#evidence/sources/-/file-1";
const AT = "2026-12-28T15:00:00Z";
const executed: ReviewEvent = {
  eventId: "terms/25",
  eventRev: 4,
  issuerId: "acme",
  instrumentId: "bond-a",
  scopeLevel: "instrument",
  triggerKind: "executed_terms",
  status: "open",
  reasonSummary: "Executed terms available",
  openedAt: AT,
  lineageRootId: 24,
  originNoteId: 24,
  currentNoteId: 25,
  dispositionNoteId: null,
  closedAt: null,
  closedByLabel: null,
  dispositionReason: null,
  canNoChange: true,
  canMarkRevised: true,
  canRevise: true,
  history: [],
  evidence: {
    replacementId: "replacement-a",
    preliminaryDocId: "pre-a",
    executedDocId: "exec-a",
    boundClaimId: "claim-acme-42",
    preliminaryUrl: PRELIMINARY,
    executedUrl: EXECUTED,
    summary: "Executed terms are available.",
  },
};
const spread: ReviewEvent = {
  ...executed,
  eventId: "spread-60",
  triggerKind: "signal_spread",
  evidence: {
    storyId: 60,
    publishedAt: AT,
    observationDate: "2026-12-28",
    beforeBps: "150",
    afterBps: "210",
    deltaBps: "60",
    sourceRef: "Signal",
    summary: "Spread moved from 150 to 210 bps.",
  },
};
const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock.mockReset());
  vi.spyOn(crypto, "randomUUID").mockReturnValue(OPERATION);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  sessionStorage.removeItem("credit-os:note-publish:25");
});

function panel(...openItems: ReviewEvent[]) {
  const summary: NoteReviewsResponse = {
    noteId: 25,
    openCount: openItems.length,
    openItems,
    historyItems: [{ ...spread, status: "no_change", dispositionReason: "Prior review reason" }],
    feedsAllowlistEmpty: true,
    manualFallback: FALLBACK,
  };
  const onStartRevision = vi.fn();
  const onDisposition = vi.fn();
  render(
    <EditionReviewPanel
      summary={summary}
      onStartRevision={onStartRevision}
      onDisposition={onDisposition}
    />,
  );
  return { onStartRevision, onDisposition };
}

const button = (name: string) => screen.getByRole("button", { name });
const reason = () => screen.getByRole("textbox", { name: "Reason for No change" });
function expectPost(path: string, body: object) {
  expect(fetchMock).toHaveBeenLastCalledWith(
    ROOT + path,
    expect.objectContaining({ method: "POST", body: JSON.stringify(body) }),
  );
}

it.each(["author", "admin", "reader"] as const)("gates review actions for the %s", (role) => {
  const author = role === "author";
  panel({
    ...executed,
    canNoChange: role !== "reader",
    canMarkRevised: author,
    canRevise: author,
  });
  const canNoChange = screen.queryByRole("button", { name: "Record No change" }) !== null;
  expect(canNoChange).toBe(role !== "reader");
  expect(screen.queryByRole("button", { name: "Mark Revised" }) !== null).toBe(author);
  expect(screen.queryByRole("button", { name: "Start linked revision" }) !== null).toBe(author);
  expect(fetchMock).not.toHaveBeenCalled();
  expect(screen.getByText(FALLBACK)).toBeVisible();
  const preliminary = screen.getByRole("link", { name: "Preliminary document" });
  expect(preliminary).toHaveAttribute("href", PRELIMINARY);
  expect(screen.getByRole("link", { name: "Executed document" })).toHaveAttribute("href", EXECUTED);
  expect(screen.getByText("Review history").closest("details")).toHaveTextContent(
    "Prior review reason",
  );
});

it("requires a reason and posts the exact No change disposition", async () => {
  const closed = { ...spread, status: "no_change" };
  fetchMock.mockResolvedValue(Response.json({ event: closed, replayed: false }));
  const { onDisposition } = panel(spread);
  expect(reason().closest("li")).toHaveTextContent("+60 bps");
  fireEvent.change(reason(), { target: { value: "   " } });
  fireEvent.click(button("Record No change"));
  expect(screen.getByRole("alert")).toHaveTextContent("Enter a reason");
  expect(fetchMock).not.toHaveBeenCalled();

  fireEvent.change(reason(), { target: { value: "  No change to the thesis.  " } });
  fireEvent.click(button("Record No change"));
  await waitFor(() => {
    expect(onDisposition).toHaveBeenCalledWith(closed);
  });
  expectPost("/reviews/spread-60/disposition", {
    disposition: "no_change",
    expected_event_rev: 4,
    operation_id: OPERATION,
    reason: "No change to the thesis.",
  });
});

it("posts the successor and shows the executed-basis refusal", async () => {
  fetchMock.mockResolvedValue(Response.json({ error: "executed_basis_required" }, { status: 422 }));
  const { onDisposition } = panel(executed);
  fireEvent.click(button("Mark Revised"));
  expect(await screen.findByRole("alert")).toHaveTextContent("executed document");
  expect(onDisposition).not.toHaveBeenCalled();
  expectPost("/reviews/terms%2F25/disposition", {
    disposition: "revised",
    expected_event_rev: 4,
    operation_id: OPERATION,
    successor_note_id: 25,
  });
});

it("loads the inherited basis and preserves its claim on an executed pin", async () => {
  const doc = {
    issuerId: "acme",
    instrumentId: "bond-a",
    docId: "pre-a",
    title: "Preliminary terms",
    stage: "preliminary",
    evidenceUrl: PRELIMINARY,
  } as const;
  const pins: DocPinsReply = {
    noteId: 25,
    pins: [{ ...doc, role: "current_basis", claimId: "claim-acme-42" }],
    availableDocuments: [
      { ...doc, docId: "exec-a", title: "Executed", stage: "executed", evidenceUrl: EXECUTED },
    ],
  };
  fetchMock
    .mockResolvedValueOnce(Response.json(pins))
    .mockResolvedValueOnce(Response.json({ rev: 8, doc_id: "exec-a", replayed: false }));
  const onPinned = vi.fn();
  render(<DocumentBasisSelector noteId={25} rev={7} canEdit onPinned={onPinned} />);
  const preliminary = await screen.findByRole("link", { name: "Preliminary terms" });
  expect(preliminary).toHaveAttribute("href", PRELIMINARY);
  expect(screen.getByText(/Claim claim-acme-42/)).toBeVisible();
  const signal: AbortSignal | null | undefined = fetchMock.mock.lastCall?.[1]?.signal;
  expect(signal).toBeInstanceOf(AbortSignal);
  expect(fetchMock).toHaveBeenLastCalledWith(ROOT + "/doc-pins", { cache: "no-store", signal });
  fireEvent.change(screen.getByRole("combobox", { name: "Document to pin" }), {
    target: { value: "exec-a" },
  });
  fireEvent.click(button("Pin current basis"));
  await waitFor(() => {
    expect(onPinned).toHaveBeenCalledWith(8);
  });
  expectPost("/doc-pins", {
    doc_id: "exec-a",
    role: "current_basis",
    expected_rev: 7,
    operation_id: OPERATION,
    claim_id: "claim-acme-42",
  });
});

it.each([
  { ids: undefined },
  { ids: [] },
  { ids: ["spread-60", "terms/25"] },
  { ids: ["spread-60", "spread-60"], rejected: true },
])("validates pending publish selection %j", async ({ ids: addressedEventIds, rejected }) => {
  const pending = {
    noteId: 25,
    expectedRev: 7,
    operationId: OPERATION,
    eligibleRowsOnly: false,
    intendedAudience: [9],
    previewDigest: "preview-digest",
    ...(addressedEventIds === undefined ? {} : { addressedEventIds }),
  };
  expect(savePendingPublish(pending)).toBe(true);
  const recovered = loadPendingPublish(25);
  expect(recovered).toStrictEqual(rejected ? null : pending);
  if (!recovered) return;
  fetchMock.mockResolvedValue(Response.json({ id: 25, status: "published", rev: 8 }));
  await notesApi.publish(25, recovered.expectedRev, recovered);
  expectPost("/publish", {
    rev: 7,
    operation_id: OPERATION,
    intended_audience: [9],
    eligible_rows_only: false,
    preview_digest: "preview-digest",
    ...(addressedEventIds === undefined ? {} : { addressed_event_ids: addressedEventIds }),
  });
});
