import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import { IssuerPicker } from "./IssuerPicker";

const SID = "0123456789abcdef0123456789abcdef";
type MsgBody = { rev: number; text: string; topicIds?: string[]; acceptPrivate?: boolean };

const baseSess: SessionReply = {
  id: SID,
  label: "public",
  state: "open",
  rev: 1,
  lastSeq: 1,
  messages: [],
  files: [],
  budget: { percent: 0, state: "OK", cause: null, since: null, remedy: null },
  adminReads: [],
};
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const pending = () => new Promise<Response>(() => undefined);
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const mockFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));
const parseBody = (init?: RequestInit): MsgBody =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as MsgBody;

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IssuerPicker (PD-1a-29, 1a-7)", () => {
  it("draws no issuer list and makes zero picker fetches before @ is typed", async () => {
    const pickerUrls: string[] = [];
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess);
      if (url.startsWith("/connected/iq/picker")) {
        pickerUrls.push(url);
        return json({ issuers: [{ key: "XP", name: "Example P", asOf: "2026-09-30" }] });
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    const textbox = await screen.findByRole("textbox");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(screen.queryByText(/issuer/i)).toBeNull();
    fireEvent.change(textbox, { target: { value: "What is leverage?" } });
    fireEvent.change(textbox, { target: { value: "Contact email@example.com" } });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(pickerUrls).toEqual([]);
  });

  it("fetches matching issuers on @Ex, deduplicates chips, and sends topicIds", async () => {
    const sent: MsgBody[] = [];
    const queries: string[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess);
      if (url.startsWith("/connected/iq/picker")) {
        queries.push(url);
        return json({
          issuers: [
            { key: "XP", name: "Example P", asOf: "2026-09-30" },
            { key: "XQ", name: "Example Q", asOf: "2026-10-15" },
          ],
        });
      }
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sent.push(parseBody(init));
        return json({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    const textbox = await screen.findByRole("textbox");
    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    const listbox = await screen.findByRole("listbox");
    expect(queries).toEqual(["/connected/iq/picker?q=Ex"]);
    expect(within(listbox).getByText("Example P")).toBeVisible();
    expect(within(listbox).getByText("2026-09-30")).toBeVisible();

    fireEvent.click(within(listbox).getByRole("option", { name: /Example P/ }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(textbox).toHaveValue("Compare ");
    expect(screen.getByRole("button", { name: "Remove Example P" })).toBeVisible();

    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    fireEvent.click(within(await screen.findByRole("listbox")).getByRole("option", { name: /P/ }));
    expect(screen.getAllByRole("button", { name: "Remove Example P" })).toHaveLength(1);

    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    fireEvent.click(within(await screen.findByRole("listbox")).getByRole("option", { name: /Q/ }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Example P" }));
    expect(screen.queryByRole("button", { name: "Remove Example P" })).toBeNull();
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(sent).toHaveLength(1);
    });
    expect(sent[0]).toEqual({ rev: 1, text: "Compare", topicIds: ["XQ"] });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Remove Example Q" })).toBeNull();
    });
  });

  it("ignores stale out-of-order picker responses when query changes", async () => {
    const first = deferred();
    const second = deferred();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/picker?q=E") return first.promise;
      if (url === "/connected/iq/picker?q=Ex") return second.promise;
      return pending();
    });
    const noop = () => undefined;
    const { rerender } = render(
      <IssuerPicker text="@E" picked={[]} onPick={noop} onRemove={noop} />,
    );
    rerender(<IssuerPicker text="@Ex" picked={[]} onPick={noop} onRemove={noop} />);
    second.resolve(
      Response.json({ issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-09-30" }] }),
    );
    expect(await screen.findByRole("option", { name: /Example Q/ })).toBeVisible();
    first.resolve(
      Response.json({ issuers: [{ key: "OLD", name: "Stale Corp", asOf: "2025-01-01" }] }),
    );
    await act(async () => {
      await first.promise;
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    });
    expect(screen.queryByText("Stale Corp")).toBeNull();
    expect(screen.getByRole("option", { name: /Example Q/ })).toBeVisible();
  });

  it("draws failure.message in an alert on 409 library_unavailable without crashing", async () => {
    const message = "The library cannot be read right now.";
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess);
      if (url === "/connected/iq/picker?q=Ex") {
        return json({ error: "library_unavailable", message }, 409);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    const textbox = await screen.findByRole("textbox");
    fireEvent.change(textbox, { target: { value: "@Ex" } });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(message)).toBeVisible();
    expect(screen.queryByRole("heading", { level: 1, name: "Page not found" })).toBeNull();
    expect(textbox).toBeVisible();
  });

  it("routes 409 iq_unavailable from picker to IQ unavailable state in IqChat", async () => {
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess);
      if (url === "/connected/iq/picker?q=Ex") {
        return json({ error: "iq_unavailable", message: "IQ off" }, 409);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "@Ex" } });
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
  });

  it("keeps picked issuer chips and omits topicIds when retrying an interrupted turn", async () => {
    const sent: MsgBody[] = [];
    const baseTurn = { kind: "turn", cause: null, draft: false, cites: [], pins: [], flags: [] };
    const sess: SessionReply = {
      ...baseSess,
      lastSeq: 2,
      messages: [
        { ...baseTurn, id: 1, seq: 1, role: "analyst", body: "Prior prompt", state: "complete" },
        { ...baseTurn, id: 2, seq: 2, role: "assistant", body: "Partial", state: "interrupted" },
      ],
    };
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(sess);
      if (url === "/connected/iq/picker?q=Ex") {
        return json({ issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-10-15" }] });
      }
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sent.push(parseBody(init));
        return json({ rev: 2, messageId: 10, lastSeq: 3 }, 202);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    const textbox = await screen.findByRole("textbox");
    fireEvent.change(textbox, { target: { value: "Draft @Ex" } });
    fireEvent.click(await screen.findByRole("option", { name: /Example Q/ }));
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(screen.getAllByText("Prior prompt")).toHaveLength(2);
    });
    expect(sent).toEqual([{ rev: 1, text: "Prior prompt" }]);
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    expect(textbox).toHaveValue("Draft ");
  });
});
