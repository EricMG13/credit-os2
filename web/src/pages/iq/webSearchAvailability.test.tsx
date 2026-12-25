import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { IqChat } from "./IqChat";
import type { SessionReply } from "./api";
import * as H from "./iqTestHelpers";
H.installIqTestCleanup();
const q = "What is Alder Foods' published guidance for 2027?";
const sid2 = "b".repeat(32);
const sessions = "/connected/iq/sessions";
const session = (id = H.TEST_SID) => `${sessions}/${id}`;
const notePath = "/connected/iq/notes/17";
const note = {
  id: 17,
  rev: 1,
  status: "draft",
  title: "Public draft",
  text: q,
  mnpi_label: "public",
};
const caps = { fork: false, memory: true, queue: true };
const unavailable = [
  ["false", { capabilities: { ...caps, webSearch: false } }],
  ["absent", { capabilities: caps }],
  ["no capabilities", {}],
  ["null capabilities", { capabilities: null }],
  ...[null, 1, "true", {}].map(
    (webSearch) => [JSON.stringify(webSearch), { capabilities: { ...caps, webSearch } }] as const,
  ),
] as const;
const available = { capabilities: { ...caps, webSearch: true } };
const button = (name: string) => screen.getByRole("button", { name });
const composer = () => within(screen.getByRole("region", { name: "Composer" }));
const web = () => composer().getByRole("button", { name: "Web search" });
const findWeb = () => screen.findByRole("button", { name: "Web search" });
const question = () => composer().getByRole("textbox", { name: "Question" });
const enterQuestion = () => fireEvent.change(question(), { target: { value: q } });
const press = (key: string, code: string) => {
  fireEvent.keyDown(web(), { key, code });
  fireEvent.keyUp(web(), { key, code });
};
const calls = (path: string) =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([input, init]) => H.urlOf(input) === path && init?.method === "POST");

const reason = "Web search is not enabled in this workbench.";
function blocked(message = reason) {
  expect(web()).toBeVisible();
  expect(web()).toHaveProperty("disabled", true);
  expect(web()).toHaveAttribute("aria-pressed", "false");
  expect(web()).toHaveAccessibleDescription(message);
  expect(composer().getByText(message)).toBeVisible();
  expect(composer().queryByText("General chat mode")).toBeNull();
  if (message !== reason) expect(composer().queryByText(reason)).toBeNull();
}

function open(
  capability: object,
  extra: Partial<SessionReply> = {},
  initialId = H.TEST_SID as string | null,
) {
  let seq = 0;
  let reply = { ...H.makeSession({ lastSeq: seq, ...extra }), ...capability };
  let poll = H.makeDeferred();
  let polling = false;
  const create = H.makeDeferred();
  const second = H.makeDeferred();
  let send = H.makeDeferred();
  let refresh: ReturnType<typeof H.makeDeferred> | undefined;
  const mark = extra.label === "private" ? "private" : "public";
  const attached = { id: 3, name: "guidance.txt", mark, state: "attached", rev: 2 };
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === session()) return refresh?.promise ?? H.jsonReply(reply);
    if (path === session(sid2)) return second.promise;
    if (path === sessions && init?.method === "POST") return create.promise;
    if (path.endsWith("/messages") && init?.method === "POST") return send.promise;
    if (path.startsWith(`${session()}/events?`) && path.endsWith("wait=25")) {
      polling = true;
      return poll.promise;
    }
    if (path === `${session()}/files`) {
      refresh = H.makeDeferred();
      return H.jsonReply(attached, 201);
    }
    if (path === notePath) return H.jsonReply(note);
    if (path === `${notePath}/publish`)
      return H.jsonReply({ error: "owner_decisions_pending" }, 422);
    return H.pendingResponse();
  });
  const view = render(<IqChat sessionId={initialId ?? undefined} navigate={vi.fn()} />);
  return {
    view,
    create,
    second,
    async acceptSend(body: unknown, status: number) {
      const waiting = send;
      send = H.makeDeferred();
      await act(async () => {
        waiting.resolve(await H.jsonReply(body, status));
      });
    },
    async next(capability: object, changes: Partial<SessionReply> = {}, interrupted = false) {
      await waitFor(() => {
        expect(polling).toBe(true);
      });
      polling = false;
      seq = Math.max(seq, 2) + 1;
      const title = `Chat updated ${seq}`;
      reply = { ...reply, capabilities: undefined, ...capability, ...changes, title, lastSeq: seq };
      const waiting = poll;
      poll = H.makeDeferred();
      waiting.resolve(
        await H.eventBatchReply(
          [
            {
              seq,
              messageId: interrupted ? 4 : null,
              kind: "state",
              body: JSON.stringify({ state: interrupted ? "interrupted" : "saved" }),
            },
          ],
          seq,
        ),
      );
      expect(await screen.findByText(title)).toBeVisible();
    },
    finishScan: () =>
      act(async () => {
        refresh?.resolve(await H.jsonReply({ ...reply, rev: 2, files: [attached] }));
      }),
  };
}

function expectSend(cos: boolean, suffix = {}, count = 1, id = H.TEST_SID) {
  const sent = calls(`${session(id)}/messages`);
  expect(sent).toHaveLength(count);
  expect(H.parseRequestBody(sent.at(-1)?.[1])).toEqual({
    rev: count === 2 && !("acknowledgePrivateWarning" in suffix) ? 2 : 1,
    text: q,
    ...(cos ? {} : { cosEnabled: false }),
    ...suffix,
  });
}

it.each([true, false])("blocks pointer and keys before Send with Credit OS %s", async (cos) => {
  open(unavailable[0][1]);
  await findWeb();
  if (!cos) fireEvent.click(button("Credit OS"));
  enterQuestion();
  const before = vi.mocked(fetch).mock.calls.length;
  for (const action of [
    () => fireEvent.click(web()),
    () => {
      press("Enter", "Enter");
    },
    () => {
      press(" ", "Space");
    },
  ]) {
    await act(async () => {
      action();
    });
    blocked();
    expect(question()).toHaveValue(q);
    expect(vi.mocked(fetch).mock.calls).toHaveLength(before);
  }
  fireEvent.click(button("Send"));
  expectSend(cos);
});

it.each(unavailable)(
  "drops an earlier choice for %s on Send and after recovery",
  async (_name, value) => {
    for (const [cos, recover, click] of [
      [true, false, false],
      [false, false, false],
      [false, true, false],
      [false, true, true],
    ] as const) {
      const chat = open(available);
      await findWeb();
      if (!cos) fireEvent.click(button("Credit OS"));
      fireEvent.click(web());
      enterQuestion();
      await chat.next(value);
      if (click) fireEvent.click(web());
      blocked();
      expect(question()).toHaveValue(q);
      expect(button("Credit OS")).toHaveAttribute("aria-pressed", String(cos));
      if (recover) {
        await chat.next(available);
        expect(web()).toBeEnabled();
        expect(web()).toHaveAttribute("aria-pressed", "false");
        expect(composer().queryByText("General chat mode")).toBeNull();
      }
      fireEvent.click(button("Send"));
      expectSend(cos);
      chat.view.unmount();
    }
  },
);

it("uses only the reply to enable pointer, Enter, Space and explicit Web on Send", async () => {
  const chat = open(unavailable[0][1]);
  await findWeb();
  blocked();
  await chat.next(available);
  expect(web()).toBeEnabled();
  expect(composer().queryByText(reason)).toBeNull();
  const before = vi.mocked(fetch).mock.calls.length;
  fireEvent.click(web());
  expect(web()).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(web());
  expect(web()).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(button("Credit OS"));
  act(() => {
    web().focus();
  });
  expect(web()).toHaveFocus();
  press("Enter", "Enter");
  expect(web()).toHaveAttribute("aria-pressed", "true");
  expect(button("Credit OS")).toHaveAttribute("aria-pressed", "false");
  press(" ", "Space");
  expect(web()).toHaveAttribute("aria-pressed", "false");
  expect(composer().queryByText("General chat mode")).toBeNull();
  expect(vi.mocked(fetch).mock.calls).toHaveLength(before);
  fireEvent.click(button("Credit OS"));
  fireEvent.click(web());
  H.sendChatPrompt(q);
  expectSend(true, { webEnabled: true });
});

it.each(["open", "recovered", "late"])("drops Web from the %s private warning", async (timing) => {
  const chat = open(available);
  await findWeb();
  fireEvent.click(button("Credit OS"));
  fireEvent.click(web());
  H.sendChatPrompt(q);
  expectSend(false, { webEnabled: true });
  const refuse = () => chat.acceptSend({ error: "private_figure_warning", matchedCount: 1 }, 409);
  if (timing !== "late") await refuse();
  await chat.next(unavailable[0][1]);
  if (timing !== "open") await chat.next(available);
  if (timing === "late") await refuse();
  fireEvent.click(await screen.findByRole("button", { name: "Send anyway" }));
  expectSend(false, { acknowledgePrivateWarning: true }, 2);
});

it("leaves Web off when retrying an interrupted answer", async () => {
  const chat = open(available);
  await findWeb();
  fireEvent.click(button("Credit OS"));
  fireEvent.click(web());
  H.sendChatPrompt(q);
  await chat.acceptSend({ rev: 2, messageId: 4, lastSeq: 2 }, 202);
  await chat.next(
    unavailable[0][1],
    {
      rev: 2,
      messages: [
        H.makeMessage({ id: 3, role: "analyst", body: q }),
        H.makeMessage({ id: 4, seq: 2, state: "interrupted" }),
      ],
    },
    true,
  );
  blocked();
  fireEvent.click(button("Retry"));
  expectSend(false, {}, 2);
});

it.each([false, true])(
  "queues a follow-up when Web is unavailable (previous choice %s)",
  async (chosen) => {
    const off = unavailable[0][1];
    const chat = open(chosen ? available : off, { messages: [H.makeMessage({ draft: true })] });
    await findWeb();
    if (chosen) {
      fireEvent.click(web());
      await chat.next(off);
    }
    blocked();
    enterQuestion();
    fireEvent.click(button("Queue"));
    const queued = calls(`${session()}/queue`);
    expect(queued).toHaveLength(1);
    expect(H.parseRequestBody(queued[0]?.[1])).toEqual({ text: q, topicIds: [] });
  },
);

it("keeps Web unavailable before any owner reply in a new chat", async () => {
  const chat = open({}, {}, null);
  blocked();
  H.sendChatPrompt(q);
  blocked();
  await act(async () => {
    chat.create.resolve(await H.jsonReply({ id: sid2, label: "public", rev: 1 }, 201));
  });
  blocked();
  expectSend(true, {}, 1, sid2);
  await chat.acceptSend({ rev: 2, messageId: 4, lastSeq: 2 }, 202);
  if (screen.queryByRole("button", { name: "Web search" })) blocked();
});

it.each([false, true])(
  "drops the choice when the mounted chat changes (switch Credit OS %s)",
  async (switchCos) => {
    const chat = open(available);
    await findWeb();
    fireEvent.click(web());
    chat.view.rerender(<IqChat sessionId={sid2} />);
    if (screen.queryByRole("button", { name: "Web search" })) blocked();
    await act(async () => {
      chat.second.resolve(
        await H.jsonReply({
          ...H.makeSession({ id: sid2, cosDefault: true }),
          ...unavailable[0][1],
        }),
      );
    });
    blocked();
    if (switchCos) fireEvent.click(button("Credit OS"));
    const cos = button("Credit OS").getAttribute("aria-pressed") === "true";
    H.sendChatPrompt(q);
    expectSend(cos, {}, 1, sid2);
  },
);

const locks = [
  ["private_session", "Web search is locked in private chats"],
  ["mnpi_marker_hit", "An attachment was flagged as confidential"],
  ["file_scan_partial_ocr", "An attachment could only be scanned in part"],
  ["file_scan_unreadable", "An attachment could not be scanned"],
  ["attachment_scan_not_recorded", "No scan is recorded for an attachment"],
  ["policy_unreadable", "Could not check web search permissions"],
  ["future_scan_code", "Web search locked"],
] as const;

it("keeps each lock reason and still blocks clean chats while Web is off", async () => {
  for (const [code, message] of locks) {
    const chat = open(unavailable[0][1], {
      webLocked: true,
      webLockReason: code,
      ...(code === "private_session" || code === "mnpi_marker_hit" ? { label: "private" } : {}),
    });
    await findWeb();
    blocked(message);
    if (code === "mnpi_marker_hit") {
      await chat.next(available);
      const before = vi.mocked(fetch).mock.calls.length;
      fireEvent.click(web());
      blocked(message);
      expect(vi.mocked(fetch).mock.calls).toHaveLength(before);
    }
    chat.view.unmount();
  }
  open(unavailable[0][1]);
  await findWeb();
  blocked();
});

it("shows one reason during attachment checks and restores the appropriate reason", async () => {
  for (const privateChat of [true, false]) {
    const privateReason = locks[0][1],
      scan = "Checking attachment scans";
    const chat = open(unavailable[0][1], {
      ideaId: 17,
      ...(privateChat
        ? { label: "private", webLocked: true, webLockReason: "private_session" }
        : {}),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Attach file" }));
    fireEvent.change(screen.getByLabelText("Attach file"), {
      target: { files: [new File(["Public guidance"], "guidance.txt", { type: "text/plain" })] },
    });
    fireEvent.click(
      screen.getByRole("radio", { name: privateChat ? "Private file" : "Public file" }),
    );
    fireEvent.click(button("Attach"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add a file" })).toBeNull();
    });
    const primary = privateChat && !composer().queryByText(scan) ? privateReason : scan;
    blocked(primary);
    expect(composer().queryByText(primary === scan ? privateReason : scan)).toBeNull();
    await chat.finishScan();
    blocked(privateChat ? privateReason : undefined);
    expect(composer().queryByText(scan)).toBeNull();
    chat.view.unmount();
  }
});

it.each(unavailable)(
  "keeps publication separate from Web availability with %s",
  async (_name, capability) => {
    for (const lock of [null, locks[2], locks[3]]) {
      const chat = open(capability, {
        ideaId: 17,
        webLocked: Boolean(lock),
        webLockReason: lock?.[0] ?? null,
      });
      await findWeb();
      blocked(lock?.[1]);
      fireEvent.click(screen.getByRole("tab", { name: "Note" }));
      const publish = await screen.findByRole("button", { name: "Publish" });
      const checks = within(screen.getByRole("form", { name: "Pre-publish checks" }));
      expect(checks.queryByText(reason)).toBeNull();
      expect(publish).toHaveProperty("disabled", Boolean(lock));
      if (lock) {
        expect(publish).toHaveAccessibleDescription(new RegExp(lock[1], "u"));
        expect(checks.getByText(lock[1])).toBeVisible();
      } else {
        expect(checks.queryByText(/private|confidential|locked|scan/i)).toBeNull();
      }
      fireEvent.click(publish);
      if (!lock) {
        await waitFor(() => expect(publish).toBeDisabled());
        expect(
          checks.getByText(
            "Publication is on hold until the owner’s publication policy is approved.",
          ),
        ).toBeVisible();
        expect(checks.queryByRole("alert")).toBeNull();
      }
      expect(calls(`${notePath}/publish`)).toHaveLength(lock ? 0 : 1);
      chat.view.unmount();
    }
  },
);
