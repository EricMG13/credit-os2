import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  savePendingPublish,
  type ComponentRights,
  type DeliveryReceipt,
  type Note,
} from "../connected/api/notesApi";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { formatUtcTimestamp, PublicationTrace } from "./PrePublishInspector";
import NoteEditorMode, { type EditorNote } from "./modes/NoteEditorMode";
import PublishedMode from "./modes/PublishedMode";
H.installIqTestCleanup();
afterEach(() => {
  sessionStorage.removeItem("credit-os:note-publish:24");
});
const NOTES = "/connected/iq/notes";
const DETAIL = NOTES + "/24";
const PUBLISHED_AT = "2026-12-27T18:44:31+02:00";
const UTC = "2026-12-27 16:44 UTC";
const EXPORT_DIGEST = "e".repeat(64);
const UNAVAILABLE = "Published edition — content unavailable until source records recover.";
function componentRights(...reasons: string[]): ComponentRights {
  const permitted = reasons.length === 0;
  const flags = {
    display: true,
    process: true,
    quote: true,
    redistribute: permitted,
    export: permitted,
  };
  return {
    ...flags,
    components: [{ componentId: "run:A1", kind: "pinned_run", ...flags, reasons }],
  };
}
const rights = componentRights();
const lineage = {
  priorEditionId: null,
  priorEditionTitle: null,
  priorEditionStatus: null,
  successorEditionId: null,
  successorEditionTitle: null,
  successorEditionStatus: null,
};
const edition: Note = {
  id: 24,
  author_id: 7,
  rev: 4,
  title: "Leverage outlook",
  text: "Liquidity covers the next maturity.",
  status: "published",
  mnpi_label: "public",
  supersedes_id: null,
  snapshot_revision_id: null,
  snapshot_html_sha256: null,
  rights,
  lineage,
  publicationStatus: "published",
  publicationReceipt: {
    authorId: 7,
    publishedAt: PUBLISHED_AT,
    eligibleRowsOnly: true,
    omittedOperations: [],
    intendedAudience: [7, 9],
    trace: {
      operationId: "publish-1",
      policyDigest: "a".repeat(64),
      contentDigest: "b".repeat(64),
      pins: [],
    },
  },
};
const receipt: DeliveryReceipt = {
  deliveryId: "delivery-1",
  operationId: "7:del-1",
  noteId: 24,
  actorId: 7,
  channel: "edition_link",
  recipientId: 9,
  recipientLabel: "Owen Cole",
  status: "delivered",
  editionUrl: "/iq?mode=note&noteId=24",
  rights,
  exportSha256: null,
  recallLimitAcknowledged: false,
  deliveredAt: PUBLISHED_AT,
};
const button = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
function editor(note = edition, viewerId = 7) {
  return render(
    <NoteEditorMode note={note} viewerId={viewerId} noteWritesEnabled publishPreviewEnabled />,
  );
}

function disclosure(summary: string) {
  const element = screen.getByText(summary).closest("details");
  if (!element) throw new Error("Missing disclosure.");
  return element;
}
const RECEIPTS_SUMMARY = "Delivery receipts & component rights";
const acknowledgeRecall = () =>
  fireEvent.click(
    screen.getByRole("checkbox", { name: /offline HTML copies cannot be recalled/u }),
  );

it("loads the reader's receipts only on first expansion and keeps the five rights in the disclosure", async () => {
  H.mockFetch((input, init) => {
    expect(H.urlOf(input)).toBe(DETAIL + "/deliveries");
    expect(init?.method).toBeUndefined();
    return H.jsonReply({ deliveries: [receipt] });
  });
  editor(edition, 9);
  expect(fetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Deliver edition link" })).toBeNull();
  expect(screen.queryByRole("table", { name: "Component rights" })).toBeNull();
  fireEvent.click(screen.getByText(RECEIPTS_SUMMARY));
  const history = await screen.findByRole("list", { name: "Delivery receipts" });
  expect(history).toHaveTextContent(/Owen Cole.*Edition link.*Delivered/u);
  expect(within(history).getByText(UTC)).toBeVisible();
  expect(within(history).getByRole("link")).toHaveAttribute("href", receipt.editionUrl);
  const matrix = within(screen.getByRole("table", { name: "Component rights" }));
  for (const name of ["Display", "Process", "Quote", "Redistribute", "Export"]) {
    expect(matrix.getByRole("columnheader", { name })).toBeVisible();
  }
  fireEvent.click(screen.getByText(RECEIPTS_SUMMARY));
  fireEvent.click(screen.getByText(RECEIPTS_SUMMARY));
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("reuses an uncertain delivery operation and displays one receipt per recorded recipient", async () => {
  const posted: unknown[] = [];
  const denied: DeliveryReceipt = {
    ...receipt,
    deliveryId: "delivery-2",
    recipientId: 7,
    recipientLabel: "Mina Patel",
    status: "withheld",
    editionUrl: null,
  };
  H.mockFetch((input, init) => {
    if (H.urlOf(input) === DETAIL + "/deliveries") {
      return H.jsonReply({ deliveries: [receipt, denied] });
    }
    expect(H.urlOf(input)).toBe(DETAIL + "/deliver");
    expect(init?.method).toBe("POST");
    posted.push(H.parseRequestBody(init));
    if (posted.length === 1) return H.jsonReply({ error: "temporary_failure" }, 503);
    return H.jsonReply({ replayed: true, deliveries: [receipt, denied] });
  });
  editor();
  click("Deliver edition link");
  expect(await screen.findByText("Could not deliver the edition link. Try again.")).toBeVisible();
  click("Deliver edition link");
  const history = await screen.findByRole("list", { name: "Delivery receipts" });
  await waitFor(() => {
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  expect(within(history).getAllByRole("listitem")).toHaveLength(2);
  expect(history).toHaveTextContent(/Mina Patel.*Withheld/u);
  expect(within(history).getAllByRole("link")).toHaveLength(1);
  expect(posted).toEqual([
    { operation_id: expect.any(String) as unknown, recipients: [7, 9], channel: "edition_link" },
    posted[0],
  ]);
});

it("shows the all-denied refusal separately from historical delivery receipts", async () => {
  H.mockFetch((input, init) => {
    expect(H.urlOf(input)).toBe(DETAIL + "/deliver");
    expect(H.parseRequestBody(init)).toMatchObject({ recipients: [9] });
    return H.jsonReply(
      {
        error: "delivery_rights_denied",
        deliveries: [{ recipientId: 9, status: "withheld", rights: { ...rights, display: false } }],
      },
      403,
    );
  });
  editor();
  fireEvent.click(screen.getByRole("checkbox", { name: "Recipient 7" }));
  click("Deliver edition link");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Delivery was withheld for all selected recipients.",
  );
  expect(screen.getByRole("list", { name: "Withheld recipients" })).toHaveTextContent(
    "Recipient 9 · Withheld",
  );
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("requires acknowledgement, downloads the HTML payload and discloses the SHA-256 in Export trace", async () => {
  const html = "<!doctype html><title>Edition 24</title>";
  const createObjectURL = vi.fn<(blob: Blob) => string>().mockReturnValue("blob:edition");
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", Object.assign(class extends URL {}, { createObjectURL, revokeObjectURL }));
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockReturnValue(undefined);
  H.mockFetch((input, init) => {
    expect(H.urlOf(input)).toBe(DETAIL + "/export");
    expect(init?.method).toBe("POST");
    expect(H.parseRequestBody(init)).toEqual({
      operation_id: expect.any(String) as unknown,
      recall_limit_acknowledged: true,
      format: "html",
    });
    return H.jsonReply({
      replayed: false,
      filename: "edition-24.html",
      exportSha256: EXPORT_DIGEST,
      payloadSha256: "f".repeat(64),
      html,
      delivery: {
        ...receipt,
        channel: "offline_html",
        editionUrl: null,
        exportSha256: EXPORT_DIGEST,
        recallLimitAcknowledged: true,
      },
    });
  });
  editor(edition, 9);
  expect(button("Download offline HTML")).toBeDisabled();
  expect(fetch).not.toHaveBeenCalled();
  acknowledgeRecall();
  click("Download offline HTML");
  expect(await screen.findByText("Offline HTML download started.")).toBeVisible();
  expect(download.mock.contexts).toMatchObject([
    { download: "edition-24.html", href: "blob:edition" },
  ]);
  const blob = createObjectURL.mock.calls[0]?.[0];
  expect(blob?.type).toBe("text/html;charset=utf-8");
  expect(blob?.size).toBe(html.length);
  await waitFor(() => {
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:edition");
  });
  expect(disclosure("Export trace")).not.toHaveAttribute("open");
  expect(screen.getByText(EXPORT_DIGEST)).not.toBeVisible();
  fireEvent.click(screen.getByText("Export trace"));
  expect(screen.getByText(EXPORT_DIGEST)).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("explains a private edition's export restriction while preserving edition-link delivery", () => {
  H.mockFetch(H.pendingResponse);
  editor({
    ...edition,
    mnpi_label: "private",
    rights: componentRights("private_mnpi_restriction"),
  });
  expect(button("Download offline HTML")).toBeDisabled();
  expect(button("Deliver edition link")).toBeEnabled();
  expect(screen.getByText(/Private or MNPI material cannot be distributed offline/u)).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});

it("blocks download if the export endpoint reports a live licence restriction", async () => {
  const denied = {
    error: "export_not_permitted",
    rights: componentRights("source_licence_no_export"),
  };
  H.mockFetch(() => H.jsonReply(denied, 403));
  editor(edition, 9);
  acknowledgeRecall();
  click("Download offline HTML");
  expect(await screen.findByText(/A source licence does not allow offline export/u)).toBeVisible();
  expect(button("Download offline HTML")).toBeDisabled();
  expect(screen.queryByText("Offline HTML download started.")).toBeNull();
});

it("renders structured, copyable trace rows and formats offset timestamps in UTC", async () => {
  const writeText = vi.fn<(value: string) => Promise<void>>().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", {
    userAgent: navigator.userAgent,
    language: navigator.language,
    clipboard: { writeText },
  });
  const trace = {
    operationId: "op-40b",
    policyDigest: "a".repeat(64),
    contentDigest: "b".repeat(64),
    buildSha: "f".repeat(40),
    venue: "d04a-isolated-proof",
    pins: [{ run_id: "A1", digest: "c".repeat(64) }],
  };
  render(<PublicationTrace trace={trace} />);
  expect(disclosure("Publication trace")).not.toHaveAttribute("open");
  fireEvent.click(screen.getByText("Publication trace"));
  expect(screen.getByText("A1").closest("dl")).toBeVisible();
  expect(screen.getByText(trace.buildSha)).toBeVisible();
  expect(screen.getByText(trace.venue)).toBeVisible();
  click("Copy content digest");
  expect(await screen.findByText("Content digest copied.")).toHaveAttribute("role", "status");
  expect(writeText).toHaveBeenCalledExactlyOnceWith(trace.contentDigest);
  expect(formatUtcTimestamp(PUBLISHED_AT)).toBe(UTC);
  expect(formatUtcTimestamp("invalid date")).toBe("invalid date");
});

it("shows only authorized lineage links and keeps a route back to Published notes", () => {
  const onSelectNote = vi.fn<(id: number) => void>();
  const onBackToPublished = vi.fn<() => void>();
  render(
    <NoteEditorMode
      note={{
        ...edition,
        lineage: {
          ...lineage,
          priorEditionId: 22,
          priorEditionTitle: "Prior",
          priorEditionStatus: "superseded",
        },
      }}
      viewerId={9}
      onSelectNote={onSelectNote}
      onBackToPublished={onBackToPublished}
    />,
  );
  fireEvent.click(screen.getByRole("link", { name: "Supersedes edition #22" }));
  expect(onSelectNote).toHaveBeenCalledExactlyOnceWith(22);
  expect(screen.queryByRole("link", { name: /Superseded by edition/u })).toBeNull();
  fireEvent.click(screen.getByRole("link", { name: "Back to Published notes" }));
  expect(onBackToPublished).toHaveBeenCalledOnce();
});

it("validates the optional reason and records withdrawal of a superseded edition with a successor", async () => {
  const historical: Note = {
    ...edition,
    rights: undefined,
    status: "superseded",
    lineage: {
      ...lineage,
      successorEditionId: 25,
      successorEditionTitle: "New terms",
      successorEditionStatus: "published",
    },
  };
  H.mockFetch((input, init) => {
    expect(H.urlOf(input)).toBe(DETAIL + "/withdraw");
    expect(H.parseRequestBody(init)).toEqual({
      rev: 4,
      successor_note_id: 25,
      reason: "Replaced by the covenant update.",
    });
    return H.jsonReply({
      ...historical,
      rev: 5,
      status: "withdrawn",
      withdrawal: {
        actorId: 7,
        successorNoteId: 25,
        reason: "Replaced by the covenant update.",
        withdrawnAt: PUBLISHED_AT,
      },
    });
  });
  editor(historical);
  expect(screen.queryByRole("button", { name: "Download offline HTML" })).toBeNull();
  click("Withdraw");
  const reason = screen.getByRole("textbox", { name: "Withdrawal reason (optional)" });
  fireEvent.change(reason, { target: { value: "  " } });
  click("Confirm withdrawal");
  expect(reason).toHaveAccessibleDescription("Enter a reason or leave the field empty.");
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.change(reason, { target: { value: " Replaced by the covenant update. " } });
  click("Confirm withdrawal");
  expect(await screen.findByRole("heading", { name: "Withdrawn edition" })).toBeVisible();
  const record = within(screen.getByRole("region", { name: "Withdrawal record" }));
  expect(record.getByText("Replaced by the covenant update.")).toBeVisible();
  expect(record.getByText(UTC)).toBeVisible();
  expect(record.getByRole("link", { name: "Superseded by edition #25" })).toBeVisible();
});

it("shows eligible-only and UTC labels on Published notes and separates the author's history", () => {
  const prior = { ...edition, id: 25, title: "Previous outlook", status: "withdrawn" } as const;
  const other = { ...prior, id: 26, author_id: 9, title: "Other history" };
  render(<PublishedMode viewerId={7} listing={{ notes: [edition, prior, other] }} />);
  const active = screen.getByRole("heading", { name: edition.title }).closest("li");
  expect(active).toHaveTextContent("Eligible rows only");
  expect(active).toHaveTextContent(UTC);
  const history = screen.getByRole("region", { name: "Edition history" });
  expect(history).toHaveTextContent(/Previous outlook.*Withdrawn edition/u);
  expect(screen.queryByText(other.title)).toBeNull();
});

const oldDraft: Note = {
  ...edition,
  rev: 3,
  status: "draft",
  rights: undefined,
  lineage: undefined,
  publicationStatus: null,
  publicationReceipt: null,
  title: "Cached original title",
  text: "Cached original prose",
  session_id: H.TEST_SID,
  entries: [
    {
      id: 4,
      author_id: 7,
      source_session_id: H.TEST_SID,
      source_message_id: 2,
      source_label: "public",
      verification_state: "unchecked",
      body: "Cached kept passage",
      created_at: PUBLISHED_AT,
    },
  ],
};
const redactedReply = {
  id: 24,
  status: "published",
  publicationStatus: "published",
  replayed: true,
};

function saveOperation() {
  expect(
    savePendingPublish({
      noteId: 24,
      expectedRev: 3,
      intendedAudience: [7, 9],
      operationId: "publish-1",
      eligibleRowsOnly: true,
      previewDigest: "c".repeat(64),
    }),
  ).toBe(true);
}

function expectNoCachedContent() {
  expect(sessionStorage.getItem("credit-os:note-publish:24")).toBeNull();
  expect(screen.queryByRole("button", { name: "Complete receipt" })).toBeNull();
  expect(screen.queryByRole("list", { name: "Kept passages" })).toBeNull();
  expect(screen.queryByText(/Cached (original|kept)/u)).toBeNull();
}

it("turns a four-field published replay into a terminal redacted edition in NoteEditorMode", async () => {
  saveOperation();
  const onNoteUpdated = vi.fn<(note: EditorNote) => void>();
  H.mockFetch((input) => {
    expect(H.urlOf(input)).toBe(DETAIL + "/publish");
    return H.jsonReply(redactedReply);
  });
  render(
    <NoteEditorMode
      note={oldDraft}
      noteWritesEnabled
      publishPreviewEnabled
      onNoteUpdated={onNoteUpdated}
    />,
  );
  expect(screen.getByRole("list", { name: "Kept passages" })).toBeVisible();
  click("Complete receipt");
  expect(await screen.findByText(UNAVAILABLE)).toHaveAttribute("role", "status");
  expectNoCachedContent();
  expect(onNoteUpdated).toHaveBeenCalledExactlyOnceWith({
    id: 24,
    rev: 3,
    status: "published",
    publicationStatus: "published",
    mnpi_label: "public",
    title: "",
    text: "",
    entries: [],
    session_id: null,
    supersedes_id: null,
    pendingOperationId: null,
    publicationReceipt: null,
  });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("clears the IqChat note cache and honors later revocation after a four-field published replay", async () => {
  saveOperation();
  let revoked = false;
  const replies: Record<string, unknown> = {
    ["/connected/iq/sessions/" + H.TEST_SID]: H.makeSession(),
    [DETAIL]: oldDraft,
    [NOTES + "?optional=1"]: { notes: [oldDraft] },
    [DETAIL + "/publish"]: redactedReply,
  };
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === DETAIL && revoked) return H.jsonReply({ error: "not_found" }, 404);
    return url in replies ? H.jsonReply(replies[url]) : H.pendingResponse();
  });
  render(
    <IqChat
      sessionId={H.TEST_SID}
      search="?mode=note&noteId=24"
      iqNoteWritesEnabled
      viewerId={7}
      flags={{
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
      }}
    />,
  );
  expect(await screen.findByRole("list", { name: "Kept passages" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "Ask" }));
  expect(await screen.findByRole("button", { name: oldDraft.title })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "Note" }));
  click("Complete receipt");
  expect(await screen.findByText(UNAVAILABLE)).toBeVisible();
  expectNoCachedContent();
  fireEvent.click(screen.getByRole("tab", { name: "Ask" }));
  expect(screen.queryByRole("button", { name: oldDraft.title })).toBeNull();
  revoked = true;
  await act(() => Promise.resolve(window.dispatchEvent(new Event("focus"))));
  fireEvent.click(screen.getByRole("tab", { name: "Note" }));
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expectNoCachedContent();
});
