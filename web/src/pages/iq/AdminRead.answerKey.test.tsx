import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  jsonReply,
  makeMessage,
  makeSession,
  mockFetch,
  NO_SPEND_MONEY,
  parseRequestBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";

const FORBIDDEN = /^(Send|Attach|Stop|Continue|Copy|Use)$/i;

function readPayload(over: Partial<SessionReply> = {}): Omit<SessionReply, "adminReads"> {
  const full = makeSession({
    label: "private",
    rev: 2,
    lastSeq: 2,
    budget: { percent: 10, state: "OK", cause: null, since: null, remedy: null },
    ...over,
  });
  return {
    id: full.id,
    label: full.label,
    state: full.state,
    rev: full.rev,
    lastSeq: full.lastSeq,
    messages: full.messages,
    files: full.files,
    budget: full.budget,
  };
}

function serveRead(onRead: (body: { reason: string }) => Promise<Response>) {
  mockFetch((input, init) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${TEST_SID}`) {
      return jsonReply(
        { error: "read_not_logged", message: "Log a reason to read this chat." },
        403,
      );
    }
    if (url === `/connected/iq/sessions/${TEST_SID}/read`) {
      return onRead(parseRequestBody(init) as { reason: string });
    }
    return pendingResponse();
  });
}

installIqTestCleanup();

describe("AdminRead and owner Admin reads log (1a-9, R-12)", () => {
  it("1a-9 draws reason box on 403 read_not_logged and renders read-only transcript", async () => {
    let postedBody: { reason: string } | undefined;
    const transcript = readPayload({
      messages: [
        makeMessage({ id: 1, seq: 1, role: "analyst", body: "What is net leverage?" }),
        makeMessage({
          seq: 2,
          body: "Net leverage is 3.8x.",
          state: "interrupted",
          cites: [{ source: "Credit Memo", run: "run-1", asOf: "2026-11-01", fileId: 5 }],
        }),
      ],
      files: [{ id: 5, name: "covenants.pdf", mark: "private", state: "attached" }],
    });
    serveRead((body) => {
      postedBody = body;
      return jsonReply(transcript);
    });
    const { container } = render(<IqChat sessionId={TEST_SID} />);
    const reasonBox = await screen.findByRole("textbox", { name: "Reason to read this chat" });
    const readButton = screen.getByRole("button", { name: "Read" });
    expect(readButton).toBeDisabled();
    fireEvent.change(reasonBox, { target: { value: "   " } });
    expect(readButton).toBeDisabled();
    fireEvent.change(reasonBox, { target: { value: "Compliance review" } });
    expect(readButton).toBeEnabled();
    fireEvent.click(readButton);
    await waitFor(() => {
      expect(postedBody).toEqual({ reason: "Compliance review" });
    });
    expect(await screen.findByText("What is net leverage?")).toBeVisible();
    expect(screen.getByText("Net leverage is 3.8x.")).toBeVisible();
    expect(screen.getByText("covenants.pdf")).toBeVisible();
    expect(screen.getByText("Credit Memo")).toBeVisible();
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const) {
      for (const el of screen.queryAllByRole(role)) expect(el).not.toHaveAccessibleName(FORBIDDEN);
    }
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("shows refusal alert on 400 reason_required and PageNotFound on 403 forbidden", async () => {
    let calls = 0;
    serveRead(() => {
      calls += 1;
      return calls === 1
        ? jsonReply({ error: "reason_required", message: "Enter a plain-text reason." }, 400)
        : jsonReply({ error: "forbidden", message: "You do not have permission to do this." }, 403);
    });
    render(<IqChat sessionId={TEST_SID} />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Reason to read this chat" }), {
      target: { value: "Audit" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Enter a plain-text reason.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Read" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it("1a-9 lists Admin reads on the owner view with name, date, and reason", async () => {
    const ownerSession = makeSession({
      rev: 2,
      lastSeq: 2,
      budget: { percent: 10, state: "OK", cause: null, since: null, remedy: null },
      adminReads: [
        { name: "Morgan Lee", at: "2026-12-20T14:30:00Z", reason: "Monthly audit check" },
        { name: "Priya Shah", at: "2026-12-20T15:00:00Z", reason: "Verify attachment mark" },
      ],
    });
    mockFetch((i) =>
      urlOf(i) === `/connected/iq/sessions/${TEST_SID}`
        ? jsonReply(ownerSession)
        : pendingResponse(),
    );
    render(<IqChat sessionId={TEST_SID} />);
    const heading = await screen.findByRole("heading", { name: "Admin reads" });
    const section = heading.closest("section");
    if (!section) throw new Error("Expected Admin reads section");
    const reads = within(section);
    const items1 = ["Morgan Lee", "2026-12-20T14:30:00Z", "Monthly audit check"];
    const items2 = ["Priya Shah", "2026-12-20T15:00:00Z", "Verify attachment mark"];
    for (const text of [...items1, ...items2]) expect(reads.getByText(text)).toBeVisible();
  });
});
