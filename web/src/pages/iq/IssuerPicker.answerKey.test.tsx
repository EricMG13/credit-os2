import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import { IssuerPicker } from "./IssuerPicker";
import {
  installIqTestCleanup,
  type IqMsgBody,
  jsonReply,
  makeDeferred,
  makeMessage,
  makeSession,
  mockFetch,
  parseMsgBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";

async function openPickerChat(opts: {
  session?: SessionReply;
  pickerUrl?: string;
  onPicker: (url: string) => Promise<Response>;
  onMessage?: (init?: RequestInit) => Promise<Response>;
  initialInput?: string;
}) {
  mockFetch((input, init) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${TEST_SID}`) {
      return jsonReply(opts.session ?? makeSession());
    }
    if (opts.pickerUrl ? url === opts.pickerUrl : url.startsWith("/connected/iq/picker")) {
      return opts.onPicker(url);
    }
    if (url === `/connected/iq/sessions/${TEST_SID}/messages` && opts.onMessage) {
      return opts.onMessage(init);
    }
    return pendingResponse();
  });
  render(<IqChat sessionId={TEST_SID} />);
  const textbox = await screen.findByRole("textbox");
  if (opts.initialInput !== undefined) {
    fireEvent.change(textbox, { target: { value: opts.initialInput } });
  }
  return textbox;
}

installIqTestCleanup();

describe("IssuerPicker (PD-1a-29, 1a-7)", () => {
  it("draws no issuer list and makes zero picker fetches before @ is typed", async () => {
    const pickerUrls: string[] = [];
    const textbox = await openPickerChat({
      onPicker: (url) => {
        pickerUrls.push(url);
        return jsonReply({ issuers: [{ key: "XP", name: "Example P", asOf: "2026-09-30" }] });
      },
    });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(screen.queryByText(/issuer/i)).toBeNull();
    fireEvent.change(textbox, { target: { value: "What is leverage?" } });
    fireEvent.change(textbox, { target: { value: "Contact email@example.com" } });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(pickerUrls).toEqual([]);
  });

  it("fetches matching issuers on @Ex, deduplicates chips, and sends topicIds", async () => {
    const sent: IqMsgBody[] = [];
    const queries: string[] = [];
    const textbox = await openPickerChat({
      onPicker: (url) => {
        queries.push(url);
        return jsonReply({
          issuers: [
            { key: "XP", name: "Example P", asOf: "2026-09-30" },
            { key: "XQ", name: "Example Q", asOf: "2026-10-15" },
          ],
        });
      },
      onMessage: (init) => {
        sent.push(parseMsgBody(init));
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
      },
      initialInput: "Compare @Ex",
    });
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
    const first = makeDeferred();
    const second = makeDeferred();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/picker?q=E") return first.promise;
      if (url === "/connected/iq/picker?q=Ex") return second.promise;
      return pendingResponse();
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
    const textbox = await openPickerChat({
      pickerUrl: "/connected/iq/picker?q=Ex",
      onPicker: () => jsonReply({ error: "library_unavailable", message }, 409),
      initialInput: "@Ex",
    });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(message)).toBeVisible();
    expect(screen.queryByRole("heading", { level: 1, name: "Page not found" })).toBeNull();
    expect(textbox).toBeVisible();
  });

  it("routes 409 iq_unavailable from picker to IQ unavailable state in IqChat", async () => {
    await openPickerChat({
      pickerUrl: "/connected/iq/picker?q=Ex",
      onPicker: () => jsonReply({ error: "iq_unavailable", message: "IQ off" }, 409),
      initialInput: "@Ex",
    });
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
  });

  it("keeps picked issuer chips and omits topicIds when retrying an interrupted turn", async () => {
    const sent: IqMsgBody[] = [];
    const sess = makeSession({
      lastSeq: 2,
      messages: [
        makeMessage({ id: 1, seq: 1, role: "analyst", body: "Prior prompt" }),
        makeMessage({
          id: 2,
          seq: 2,
          role: "assistant",
          body: "Partial",
          state: "interrupted",
        }),
      ],
    });
    const textbox = await openPickerChat({
      session: sess,
      pickerUrl: "/connected/iq/picker?q=Ex",
      onPicker: () =>
        jsonReply({ issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-10-15" }] }),
      onMessage: (init) => {
        sent.push(parseMsgBody(init));
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 3 }, 202);
      },
      initialInput: "Draft @Ex",
    });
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
