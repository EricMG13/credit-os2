import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, vi } from "vitest";
import type { AdminStopsReply, MessageReply, SessionReply, TranscriptEntry } from "./api";

export const TEST_SID = "0123456789abcdef0123456789abcdef";
export const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;

export type IqMsgBody = { rev: number; text: string; topicIds?: string[]; acceptPrivate?: boolean };
export type IqTestEvent = { seq: number; messageId: number | null; kind: string; body: string };

export function makeMessage(over: Partial<MessageReply> = {}): MessageReply {
  return {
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
    ...over,
  };
}

export function makeSession<Entry extends TranscriptEntry = MessageReply>(
  over: Partial<SessionReply<Entry>> = {},
): SessionReply<Entry> {
  return {
    id: TEST_SID,
    label: "public",
    state: "open",
    rev: 1,
    lastSeq: 1,
    messages: [],
    files: [],
    budget: { percent: 0, state: "OK", cause: null, since: null, remedy: null },
    adminReads: [],
    ...over,
  };
}

export function makeAdminStops(overrides: Partial<AdminStopsReply> = {}): AdminStopsReply {
  return {
    stops: [],
    unknown: [],
    unattributed: 0,
    analysts: [],
    settings: { cap: 20, allowance: 5 },
    highestRatio: null,
    ...overrides,
  };
}

export function urlOf(input: RequestInfo | URL): string {
  return typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
}

export function pendingResponse(): Promise<Response> {
  return new Promise<Response>(() => undefined);
}

export function jsonReply(data: unknown, status = 200): Promise<Response> {
  return Promise.resolve(Response.json(data, { status }));
}

export function mockFetch(fn: typeof fetch): void {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));
}

export function parseRequestBody(init?: RequestInit): unknown {
  return JSON.parse(typeof init?.body === "string" ? init.body : "{}") as unknown;
}

export function parseMsgBody(init?: RequestInit): IqMsgBody {
  return parseRequestBody(init) as IqMsgBody;
}

export function makeDeferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

export function eventBatchReply(events: IqTestEvent[], lastSeq: number): Promise<Response> {
  return jsonReply({ events, lastSeq, more: false });
}

export function sendChatPrompt(text: string): void {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

export async function expectStoppedAlert(
  container: HTMLElement,
  texts: readonly string[],
  getBudgetCalls: () => number,
): Promise<void> {
  const alert = await screen.findByRole("alert");
  for (const text of texts) expect(within(alert).getByText(text)).toBeVisible();
  expect(getBudgetCalls()).toBe(1);
  expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
}

export function installIqTestCleanup(): void {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
}
