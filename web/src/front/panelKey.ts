// Shared helpers for the front panel's answer keys (plan rows KW1.1 and KW1.5). Not a test file.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { randomBytes } from "node:crypto";
import { afterEach, expect, vi } from "vitest";
import copy from "./keys/panel-copy.json";

export interface Call {
  path: string;
  method: string;
  body: unknown;
  contentType: string | null;
}

export type Handler = (call: Call) => Response | Promise<Response>;

export const [EMAIL, PASSCODE] = copy.signIn.fields as [string, string];
export const ADA = { id: 1, display_name: "Ada Analyst", profile_type: "reader" };

export const generated = (length: number) => randomBytes(32).toString("base64url").slice(0, length);
export const address = () => `${generated(6).toLowerCase()}@example.org`;
export const reply = (status: number, body: unknown) => Response.json(body, { status });
export const signedIn = () => reply(200, { account: ADA });
export const me = (account: typeof ADA | null) => reply(200, { account });

function pathOf(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.pathname;
  return new URL(input.url).pathname;
}

export function stubFetch(handler: Handler) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const raw = init?.body;
      const call: Call = {
        path: pathOf(input),
        method: init?.method ?? "GET",
        body: typeof raw === "string" ? (JSON.parse(raw) as unknown) : undefined,
        contentType: new Headers(init?.headers).get("content-type"),
      };
      calls.push(call);
      return Promise.resolve(handler(call));
    }),
  );
  return calls;
}

export const posts = (calls: Call[]) => calls.filter((call) => call.method === "POST");

export function registerCleanup() {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
}

export function field(label: string) {
  return screen.getByLabelText<HTMLInputElement>(label);
}

export function fill(label: string, value: string) {
  fireEvent.change(field(label), { target: { value } });
}

export function press(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

export function fillSignIn(email = address(), passcode = generated(16)) {
  fill(EMAIL, email);
  fill(PASSCODE, passcode);
  return { email, passcode };
}

export async function expectMessage(text: string) {
  await waitFor(() => {
    expect(screen.getByRole("alert").textContent).toBe(text);
  });
  expect(screen.getAllByRole("alert")).toHaveLength(1);
}

export interface WaitingRound {
  /** Renders the panel, fills the form and presses its submit button. */
  start: () => void;
  waiting: string;
  idle: string;
  refusalBody: string;
  refusalWords: string;
}

export async function expectWaitingRound(round: WaitingRound) {
  let release: (response: Response) => void = () => undefined;
  const calls = stubFetch(
    () =>
      new Promise<Response>((resolve) => {
        release = resolve;
      }),
  );
  round.start();
  const button = await screen.findByRole("button", { name: round.waiting });
  expect(button).toBeDisabled();
  fireEvent.click(button);
  const form = button.closest("form");
  if (form) fireEvent.submit(form);
  expect(posts(calls)).toHaveLength(1);
  release(reply(401, { error: round.refusalBody }));
  await expectMessage(round.refusalWords);
  expect(screen.getByRole("button", { name: round.idle })).toBeEnabled();
  expect(posts(calls)).toHaveLength(1);
}
