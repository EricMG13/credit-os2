// The answer key for the front panel's sign-in mode (plan rows KW1.1 and KW1.5). A panel with no
// invite mode passes it. The words are the frozen keys/panel-copy.json.
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import copy from "./keys/panel-copy.json";
import {
  ADA,
  EMAIL,
  PASSCODE,
  address,
  expectMessage,
  expectWaitingRound,
  field,
  fill,
  fillSignIn,
  generated,
  me,
  posts,
  press,
  registerCleanup,
  reply,
  signedIn,
  stubFetch,
} from "./panelKey";
import { SignInPanel } from "./SignInPanel";

registerCleanup();

describe("sign-in mode words and fields", () => {
  it("shows the heading, lead, both fields, the button and the switch of the key", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    expect(screen.getByRole("heading", { name: copy.signIn.heading })).toBeInTheDocument();
    expect(screen.getByText(copy.signIn.lead)).toBeInTheDocument();
    for (const label of copy.signIn.fields) expect(field(label)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.signIn.button })).toBeEnabled();
    expect(screen.queryByText(copy.invite.lead)).toBeNull();
    expect(screen.queryByText(copy.invite.showPasscode)).toBeNull();
    expect(screen.queryAllByRole("alert").length).toBeLessThanOrEqual(1);
  });

  it("KW1.5: the email is type=email, autocomplete=username; the passcode is password, current-password", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    expect(field(EMAIL)).toHaveAttribute("type", "email");
    expect(field(EMAIL)).toHaveAttribute("autocomplete", "username");
    expect(field(PASSCODE)).toHaveAttribute("type", "password");
    expect(field(PASSCODE)).toHaveAttribute("autocomplete", "current-password");
  });
});

const signInCases: [string, string, () => void][] = [
  [
    "emailEmpty",
    copy.messages.emailEmpty,
    () => {
      fill(PASSCODE, generated(16));
    },
  ],
  [
    "passcodeEmpty",
    copy.messages.passcodeEmpty,
    () => {
      fill(EMAIL, address());
    },
  ],
];

describe("sign-in messages from their real triggers", () => {
  it.each(signInCases)("%s: the message shows and nothing is sent", async (_n, text, setup) => {
    const calls = stubFetch(() => signedIn());
    render(<SignInPanel onSignedIn={vi.fn()} />);
    setup();
    press(copy.signIn.button);
    await expectMessage(text);
    expect(calls).toHaveLength(0);
  });

  const refusals: [string, string, number, unknown][] = [
    ["signIn401", copy.messages.signIn401, 401, { error: "not recognised" }],
    ["locked429", copy.messages.locked429, 429, { error: "locked" }],
    ["busy429", copy.messages.busy429, 429, { error: "busy" }],
    ["forbidden403", copy.messages.forbidden403, 403, { error: "forbidden" }],
    ["unreachable (500)", copy.messages.unreachable, 500, { error: "boom" }],
    ["unreachable (400)", copy.messages.unreachable, 400, { error: "bad request" }],
    ["unreachable (422)", copy.messages.unreachable, 422, { error: "unprocessable" }],
  ];

  it.each(refusals)(
    "%s: shows its words; the passcode is emptied, the email kept",
    async (_n, text, status, body) => {
      const calls = stubFetch(() => reply(status, body));
      const onSignedIn = vi.fn();
      render(<SignInPanel onSignedIn={onSignedIn} />);
      const { email } = fillSignIn();
      press(copy.signIn.button);
      await expectMessage(text);
      expect(field(EMAIL).value).toBe(email);
      expect(field(PASSCODE).value).toBe("");
      expect(posts(calls)).toHaveLength(1);
      expect(calls.filter((call) => call.path === "/auth/me")).toHaveLength(0);
      expect(onSignedIn).not.toHaveBeenCalled();
    },
  );

  it("unreachable: a request that gets no reply shows its words", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("network"))),
    );
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    const { email, passcode } = fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.unreachable);
    expect(field(EMAIL).value).toBe(email);
    expect(field(PASSCODE).value).toBe(passcode);
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("unreachable: a 502 reply with an HTML body shows its words and keeps the email", async () => {
    stubFetch(
      () =>
        new Response("<html><body>Bad gateway</body></html>", {
          status: 502,
          headers: { "content-type": "text/html" },
        }),
    );
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    const { email } = fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.unreachable);
    expect(field(EMAIL).value).toBe(email);
    expect(field(PASSCODE).value).toBe("");
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("cookieNotKept: signed in but /auth/me shows no account", async () => {
    const calls = stubFetch((call) => (call.path === "/auth/me" ? me(null) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.cookieNotKept);
    expect(calls.map((call) => `${call.method} ${call.path}`)).toEqual([
      "POST /auth/sign-in",
      "GET /auth/me",
    ]);
    expect(onSignedIn).not.toHaveBeenCalled();
  });
});

describe("the sign-in request and the hand-off", () => {
  it("sign-in posts exactly {email, passcode} as JSON, then reads /auth/me, then calls onSignedIn once", async () => {
    const calls = stubFetch((call) => (call.path === "/auth/me" ? me(ADA) : signedIn()));
    const onSignedIn = vi.fn(() => {
      expect(calls.map((call) => call.path)).toEqual(["/auth/sign-in", "/auth/me"]);
    });
    render(<SignInPanel onSignedIn={onSignedIn} />);
    const { email, passcode } = fillSignIn();
    press(copy.signIn.button);
    await waitFor(() => {
      expect(onSignedIn).toHaveBeenCalledTimes(1);
    });
    expect(calls[0]).toMatchObject({ path: "/auth/sign-in", method: "POST" });
    expect(calls[0]?.body).toEqual({ email, passcode });
    expect(calls[0]?.contentType).toContain("application/json");
    expect(calls[1]).toMatchObject({ path: "/auth/me", method: "GET" });
  });

  it("onSignedIn waits for /auth/me to answer", async () => {
    let answer: (response: Response) => void = () => undefined;
    const calls = stubFetch((call) =>
      call.path === "/auth/me"
        ? new Promise<Response>((resolve) => {
            answer = resolve;
          })
        : signedIn(),
    );
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await waitFor(() => {
      expect(calls.some((call) => call.path === "/auth/me")).toBe(true);
    });
    expect(onSignedIn).not.toHaveBeenCalled();
    answer(me(ADA));
    await waitFor(() => {
      expect(onSignedIn).toHaveBeenCalledTimes(1);
    });
  });
});

describe("waiting", () => {
  it("sign-in: shows its waiting words, disables the button, and a second press sends nothing", async () => {
    await expectWaitingRound({
      start: () => {
        render(<SignInPanel onSignedIn={vi.fn()} />);
        fillSignIn();
        press(copy.signIn.button);
      },
      waiting: copy.signIn.waiting,
      idle: copy.signIn.button,
      refusalBody: "not recognised",
      refusalWords: copy.messages.signIn401,
    });
  });
});
