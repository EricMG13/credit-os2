import { act, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

H.installIqTestCleanup();

it("keeps Web search blocked when the first A load succeeds after returning to A", async () => {
  const sidB = "b".repeat(32);
  const a = `/connected/iq/sessions/${H.TEST_SID}`;
  const b = `/connected/iq/sessions/${sidB}`;
  const question = "What is Alder Foods' published guidance for 2027?";
  const currentText = "Current chat response.";
  const capabilities = { fork: false, memory: true, queue: true, webSearch: false };
  const current = {
    ...H.makeSession({
      cosDefault: true,
      messages: [H.makeMessage({ body: currentText })],
    }),
    capabilities,
  };
  const stale = { ...current, capabilities: { ...capabilities, webSearch: true } };
  const obsolete = H.makeDeferred();
  const web = () => screen.getByRole("button", { name: "Web search" });
  const expectBlocked = () => {
    expect(web()).toBeVisible();
    expect(web()).toBeDisabled();
    expect(web()).toHaveAttribute("aria-pressed", "false");
  };
  let readsA = 0;

  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    const method = init?.method ?? "GET";
    if (method === "GET" && path === a) {
      readsA += 1;
      return readsA === 1 ? obsolete.promise : H.jsonReply(current);
    }
    if (method === "GET" && path === b) {
      return H.jsonReply({ ...stale, id: sidB, lastSeq: 0, messages: [] });
    }
    if (method === "POST" && path === `${a}/messages`) {
      return H.jsonReply({ rev: 2, messageId: 3, lastSeq: 2 });
    }
    // The sidebar loads the session list even when its panel is hidden.
    if (method === "GET" && path === "/connected/iq/sessions") {
      return H.jsonReply({ sessions: [] });
    }
    // Leave ancillary IQ reads pending, as in the availability suite. Never accept other writes.
    if (method === "GET" && path.startsWith("/connected/iq/")) return H.pendingResponse();
    throw new Error(`Unexpected IQ request: ${method} ${path}`);
  });

  const view = render(<IqChat sessionId={H.TEST_SID} />);
  const firstA = vi.mocked(fetch).mock.calls.find(([input]) => H.urlOf(input) === a);
  const signal = firstA?.[1]?.signal;
  expect(signal?.aborted).toBe(false);

  view.rerender(<IqChat sessionId={sidB} />);
  await waitFor(() => {
    expect(web()).toBeEnabled();
  });
  expect(signal?.aborted).toBe(true);

  view.rerender(<IqChat sessionId={H.TEST_SID} />);
  expect(await screen.findByText(currentText)).toBeVisible();
  expect(readsA).toBe(2);
  expectBlocked();

  const staleReply = Response.json(stale);
  const staleJson = vi.spyOn(staleReply, "json");
  await act(async () => {
    obsolete.resolve(staleReply);
    await obsolete.promise;
    await waitFor(() => {
      expect(staleJson).toHaveBeenCalledTimes(1);
    });
    await expect(staleJson.mock.results[0]?.value).resolves.toEqual(stale);
  });
  expectBlocked();

  H.sendChatPrompt(question);
  expect(await screen.findByText(question)).toBeVisible();
  const posts = vi.mocked(fetch).mock.calls.filter(([input, init]) => {
    return init?.method === "POST" && H.urlOf(input).split("?", 1)[0]?.endsWith("/messages");
  });
  expect(posts).toHaveLength(1);
  const post = posts[0];
  if (!post) throw new Error("Missing message request");
  const [input, init] = post;
  expect(H.urlOf(input)).toBe(`${a}/messages`);
  expect(H.parseRequestBody(init)).toStrictEqual({ rev: 1, text: question });
  expect(vi.mocked(fetch).mock.results.filter(({ type }) => type === "throw")).toEqual([]);
});
