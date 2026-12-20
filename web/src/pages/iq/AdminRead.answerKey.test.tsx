import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";

const SID = "0123456789abcdef0123456789abcdef";
const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;
const FORBIDDEN = /^(Send|Attach|Stop|Continue|Copy|Use)$/i;
type Msg = SessionReply["messages"][number];
const BASE_MSG: Msg = {
  id: 2,
  seq: 1,
  role: "assistant",
  kind: "turn",
  body: "",
  state: "complete",
  cause: null,
  draft: false,
  cites: [],
  pins: [],
  flags: [],
};
const BASE_READ: Omit<SessionReply, "adminReads"> = {
  id: SID,
  label: "private",
  state: "open",
  rev: 2,
  lastSeq: 2,
  messages: [],
  files: [],
  budget: { percent: 10, state: "OK", cause: null, since: null, remedy: null },
};
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const pending = () => new Promise<Response>(() => undefined);
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
function serveRead(onRead: (body: { reason: string }) => Response | Promise<Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) {
        return json({ error: "read_not_logged", message: "Log a reason to read this chat." }, 403);
      }
      if (url === `/connected/iq/sessions/${SID}/read`) {
        const raw = typeof init?.body === "string" ? init.body : "{}";
        return onRead(JSON.parse(raw) as { reason: string });
      }
      return pending();
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AdminRead and owner Admin reads log (1a-9, R-12)", () => {
  it("1a-9 draws reason box on 403 read_not_logged and renders read-only transcript", async () => {
    let postedBody: { reason: string } | undefined;
    const transcript = {
      ...BASE_READ,
      messages: [
        { ...BASE_MSG, id: 1, seq: 1, role: "analyst", body: "What is net leverage?" },
        {
          ...BASE_MSG,
          seq: 2,
          body: "Net leverage is 3.8x.",
          state: "interrupted",
          cites: [{ source: "Credit Memo", run: "run-1", asOf: "2026-11-01", fileId: 5 }],
        },
      ],
      files: [{ id: 5, name: "covenants.pdf", mark: "private", state: "attached" }],
    };
    serveRead((body) => {
      postedBody = body;
      return json(transcript);
    });
    const { container } = render(<IqChat sessionId={SID} />);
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
        ? json({ error: "reason_required", message: "Enter a plain-text reason." }, 400)
        : json({ error: "forbidden", message: "You do not have permission to do this." }, 403);
    });
    render(<IqChat sessionId={SID} />);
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
    const ownerSession: SessionReply = {
      ...BASE_READ,
      label: "public",
      adminReads: [
        { name: "Morgan Lee", at: "2026-12-20T14:30:00Z", reason: "Monthly audit check" },
        { name: "Priya Shah", at: "2026-12-20T15:00:00Z", reason: "Verify attachment mark" },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((i) =>
        urlOf(i) === `/connected/iq/sessions/${SID}` ? json(ownerSession) : pending(),
      ),
    );
    render(<IqChat sessionId={SID} />);
    const heading = await screen.findByRole("heading", { name: "Admin reads" });
    const section = heading.closest("section");
    if (!section) throw new Error("Expected Admin reads section");
    const reads = within(section);
    const items1 = ["Morgan Lee", "2026-12-20T14:30:00Z", "Monthly audit check"];
    const items2 = ["Priya Shah", "2026-12-20T15:00:00Z", "Verify attachment mark"];
    for (const text of [...items1, ...items2]) expect(reads.getByText(text)).toBeVisible();
  });
});
