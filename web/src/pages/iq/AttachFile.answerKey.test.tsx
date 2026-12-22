import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { AttachFile } from "./AttachFile";
import { AttachPopover } from "./AttachPopover";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  jsonReply,
  makeSession,
  mockFetch,
  NO_SPEND_MONEY,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";

const PRIVATE_SENTENCE =
  "Reading this will turn the chat private, and it cannot be made public again. " +
  "You can start a separate chat instead.";
type HeadersSeen = Record<"mark" | "rev" | "name" | "replaces" | "acceptPrivate", string | null>;
const up = () => undefined;
const pick = (el: HTMLElement, name: string, type = "text/plain") => {
  fireEvent.change(el, { target: { files: [new File(["data"], name, { type })] } });
};
function headersOf(init?: RequestInit): HeadersSeen {
  const h = new Headers(init?.headers);
  return {
    mark: h.get("X-IQ-File-Mark"),
    rev: h.get("X-IQ-Rev"),
    name: h.get("X-IQ-File-Name"),
    replaces: h.get("X-IQ-Replaces"),
    acceptPrivate: h.get("X-IQ-Accept-Private"),
  };
}
function serveChat(
  sessions: SessionReply[],
  onFile: (h: HeadersSeen, n: number) => Promise<Response>,
) {
  let gets = 0;
  let posts = 0;
  mockFetch((input, init) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${TEST_SID}`) {
      const reply = sessions[Math.min(gets, sessions.length - 1)] ?? makeSession();
      gets += 1;
      return jsonReply(reply);
    }
    if (url === `/connected/iq/sessions/${TEST_SID}/files`) {
      posts += 1;
      return onFile(headersOf(init), posts);
    }
    return pendingResponse();
  });
}
function attachFromForm(name: string, mark: "Public file" | "Private file", type?: string) {
  pick(screen.getByLabelText("Attach file"), name, type);
  fireEvent.click(screen.getByRole("radio", { name: mark }));
  fireEvent.click(screen.getByRole("button", { name: "Attach" }));
}

installIqTestCleanup();

describe("AttachFile (1a-8, R-17)", () => {
  it("1a-8 disables Attach without a mark and sends headers once chosen", async () => {
    const row = { id: 10, name: "notes.txt", mark: "public", state: "attached" };
    let seen: HeadersSeen | undefined;
    serveChat([makeSession({ rev: 2 }), makeSession({ rev: 3, files: [row] })], (h) => {
      seen = h;
      return jsonReply({ ...row, rev: 3 }, 201);
    });
    const { container } = render(<IqChat sessionId={TEST_SID} />);
    const input = await screen.findByLabelText("Attach file");
    const pub = screen.getByRole("radio", { name: "Public file" });
    const attach = screen.getByRole("button", { name: "Attach" });
    expect(pub).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "Private file" })).not.toBeChecked();
    expect(attach).toBeDisabled();
    pick(input, "notes.txt");
    expect(attach).toBeDisabled();
    fireEvent.click(pub);
    expect(attach).toBeEnabled();
    fireEvent.click(attach);
    await waitFor(() => {
      expect(seen).toMatchObject({ mark: "public", rev: "2", name: "notes.txt" });
    });
    expect([seen?.replaces, seen?.acceptPrivate]).toEqual([null, null]);
    expect(await screen.findByText("notes.txt")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("displays the refusal message when 400 unmarked is returned", async () => {
    serveChat([], () =>
      jsonReply({ error: "unmarked", message: "The file needs a public or private mark." }, 400),
    );
    render(<AttachFile sessionId={TEST_SID} rev={1} files={[]} onUploaded={up} />);
    attachFromForm("unmarked.txt", "Public file");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The file needs a public or private mark.")).toBeVisible();
  });

  it("R-17 opens private modal on 409 label_would_rise and resends with accept", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const row = { id: 11, name: "memo.pdf", mark: "private", state: "attached" };
    const uploads: HeadersSeen[] = [];
    const after = makeSession({ rev: 5, label: "private", files: [row] });
    serveChat([makeSession({ rev: 4 }), after], (h, n) => {
      uploads.push(h);
      return n === 1
        ? jsonReply({ error: "label_would_rise", message: PRIVATE_SENTENCE }, 409)
        : jsonReply({ ...row, rev: 5 }, 201);
    });
    render(<IqChat sessionId={TEST_SID} navigate={navigate} />);
    await screen.findByLabelText("Attach file");
    attachFromForm("memo.pdf", "Private file", "application/pdf");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(PRIVATE_SENTENCE)).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Start a separate chat" })).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(uploads).toHaveLength(2);
    });
    expect(uploads[0]?.acceptPrivate).toBeNull();
    expect(uploads[1]).toMatchObject({ mark: "private", rev: "4", acceptPrivate: "true" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(await screen.findByText("memo.pdf")).toBeVisible();
    expect(navigate).not.toHaveBeenCalled();
  });

  it("R-17 navigates to /iq when Start a separate chat is chosen", async () => {
    const nav = vi.fn<(path: string) => void>();
    serveChat([], () => jsonReply({ error: "label_would_rise", message: PRIVATE_SENTENCE }, 409));
    render(<AttachFile sessionId={TEST_SID} rev={2} files={[]} onUploaded={up} onNavigate={nav} />);
    attachFromForm("deal.txt", "Private file");
    fireEvent.click(within(await screen.findByRole("dialog")).getByText("Start a separate chat"));
    expect(nav).toHaveBeenCalledWith("/iq");
  });

  it("R-17 keeps original X-IQ-Rev when rev advances before confirming", async () => {
    const revs: (string | null)[] = [];
    serveChat([], (h, n) => {
      revs.push(h.rev);
      return n === 1
        ? jsonReply({ error: "label_would_rise", message: PRIVATE_SENTENCE }, 409)
        : jsonReply({ id: 30, rev: 9 }, 201);
    });
    const { rerender } = render(
      <AttachFile sessionId={TEST_SID} rev={2} files={[]} onUploaded={up} />,
    );
    attachFromForm("q.txt", "Private file");
    const btn = await screen.findByRole("button", { name: "Turn this chat private" });
    rerender(<AttachFile sessionId={TEST_SID} rev={9} files={[]} onUploaded={up} />);
    fireEvent.click(btn);
    await waitFor(() => {
      expect(revs).toEqual(["2", "2"]);
    });
  });

  it("R-17 replaces an attached row sending X-IQ-Replaces and X-IQ-Rev", async () => {
    const oldRow = { id: 21, name: "old.txt", mark: "public", state: "attached" };
    const newRow = { id: 22, name: "new.txt", mark: "public", state: "attached" };
    let seen: HeadersSeen | undefined;
    const replacedRow = { ...oldRow, state: "replaced" };
    const after = makeSession({ rev: 8, files: [replacedRow, newRow] });
    serveChat([makeSession({ rev: 7, files: [oldRow] }), after], (h) => {
      seen = h;
      return jsonReply({ ...newRow, rev: 8 }, 201);
    });
    render(<IqChat sessionId={TEST_SID} />);
    const rowEl = (await screen.findByText("old.txt")).closest("li");
    if (!rowEl) throw new Error("Expected file list item");
    const row = within(rowEl);
    fireEvent.click(row.getByRole("button", { name: "Replace" }));
    const confirmBtn = row.getByRole("button", { name: "Confirm replace" });
    expect(confirmBtn).toBeDisabled();
    pick(row.getByLabelText("Replacement file"), "new.txt");
    fireEvent.click(row.getByRole("radio", { name: "Public file" }));
    fireEvent.click(confirmBtn);
    await waitFor(() => {
      expect(seen).toMatchObject({ replaces: "21", rev: "7", name: "new.txt" });
    });
    expect(await screen.findByText("new.txt")).toBeVisible();
    expect(screen.getByText("Replaced")).toBeVisible();
  });
});

describe("AttachPopover", () => {
  it("creates a session on marked drop submission and uses the new revision", async () => {
    const onEnsureSession = vi.fn().mockResolvedValue({ id: TEST_SID, rev: 7 });
    const onAttached = vi.fn();
    const onClose = vi.fn();
    const upload = vi.fn(() => jsonReply({ id: 1, rev: 8 }, 201));
    serveChat([], upload);
    const droppedFile = new File(["notes"], "notes.txt", { type: "text/plain" });
    const props = { droppedFile, onEnsureSession, onAttached, onClose };
    render(<AttachPopover {...props} />);
    const attach = screen.getByRole("button", { name: "Attach", exact: true });
    expect(screen.getByText("notes.txt")).toBeVisible();
    expect(attach).toBeDisabled();
    fireEvent.submit(attach.closest("form") ?? attach);
    expect(onEnsureSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("radio", { name: "Public file" }));
    fireEvent.click(attach);
    await waitFor(() => {
      expect(onAttached).toHaveBeenCalledExactlyOnceWith(TEST_SID);
    });
    expect(onEnsureSession).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledOnce();
    expect(upload).toHaveBeenCalledExactlyOnceWith(
      { name: "notes.txt", mark: "public", rev: "7", replaces: null, acceptPrivate: null },
      1,
    );
  });

  it("keeps the same lazy session when a private attachment needs confirmation", async () => {
    const onEnsureSession = vi.fn().mockResolvedValue({ id: TEST_SID, rev: 4 });
    const onAttached = vi.fn();
    const uploads: HeadersSeen[] = [];
    serveChat([], (headers, attempt) => {
      uploads.push(headers);
      return attempt === 1
        ? jsonReply({ error: "label_would_rise", message: PRIVATE_SENTENCE }, 409)
        : jsonReply({ id: 2, rev: 5 }, 201);
    });
    render(
      <AttachPopover onEnsureSession={onEnsureSession} onAttached={onAttached} onClose={vi.fn()} />,
    );
    attachFromForm("private.txt", "Private file");
    const dialog = await screen.findByRole("dialog", { name: "Make this chat private?" });
    expect(onAttached).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(onAttached).toHaveBeenCalledExactlyOnceWith(TEST_SID);
    });
    expect(onEnsureSession).toHaveBeenCalledOnce();
    expect(uploads.map(({ rev, acceptPrivate }) => [rev, acceptPrivate])).toEqual([
      ["4", null],
      ["4", "true"],
    ]);
  });

  it("requires a fresh mark when a different file is dropped into the open popover", () => {
    const props = { sessionId: TEST_SID, rev: 1, onAttached: vi.fn(), onClose: vi.fn() };
    const { rerender } = render(<AttachPopover {...props} droppedFile={new File([], "old.txt")} />);
    fireEvent.click(screen.getByRole("radio", { name: "Public file" }));
    expect(screen.getByRole("button", { name: "Attach" })).toBeEnabled();
    rerender(<AttachPopover {...props} droppedFile={new File([], "new.txt")} />);
    expect(screen.getByText("new.txt")).toBeVisible();
    expect(screen.getByRole("button", { name: "Attach" })).toBeDisabled();
  });
});
