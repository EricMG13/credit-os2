// The answer key for the front panel's invite mode and the switch to it (plan rows KW1.1 and KW1.5).
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import copy from "./keys/panel-copy.json";
import {
  ADA,
  EMAIL,
  PASSCODE,
  expectMessage,
  expectWaitingRound,
  address,
  fill,
  field,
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

const [, INVITE_CODE, NEW_PASSCODE] = copy.invite.fields as [string, string, string];

function openInvite() {
  render(<SignInPanel onSignedIn={vi.fn()} />);
  press(copy.signIn.switch);
}

function fillInvite(over: { email?: string; code?: string; passcode?: string } = {}) {
  const values = {
    email: over.email ?? address(),
    code: over.code ?? "ABCD-EFGH-JKLM",
    passcode: over.passcode ?? generated(16),
  };
  fill(EMAIL, values.email);
  fill(INVITE_CODE, values.code);
  fill(NEW_PASSCODE, values.passcode);
  return values;
}

describe("the switch to invite", () => {
  it("the switch to the invite form is there in sign-in mode", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    expect(screen.getByRole("button", { name: copy.signIn.switch })).toBeInTheDocument();
  });
});

describe("Show passcode does not leak across modes", () => {
  it("back to sign in the Passcode field is a password; invite again starts hidden", () => {
    openInvite();
    fireEvent.click(screen.getByText(copy.invite.showPasscode));
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "text");
    press(copy.invite.switch);
    expect(field(PASSCODE)).toHaveAttribute("type", "password");
    press(copy.signIn.switch);
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "password");
  });
});

describe("invite mode words and fields", () => {
  it("shows the heading, lead, three fields, placeholder, hint, control, button and switch", () => {
    openInvite();
    expect(screen.getByRole("heading", { name: copy.invite.heading })).toBeInTheDocument();
    expect(screen.getByText(copy.invite.lead)).toBeInTheDocument();
    for (const label of copy.invite.fields) expect(field(label)).toBeInTheDocument();
    expect(field(INVITE_CODE)).toHaveAttribute("placeholder", copy.invite.codePlaceholder);
    expect(screen.getByText(copy.invite.passcodeHint)).toBeInTheDocument();
    expect(screen.getByText(copy.invite.showPasscode)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.invite.button })).toBeEnabled();
    expect(screen.getByRole("button", { name: copy.invite.switch })).toBeInTheDocument();
    expect(screen.queryByText(copy.signIn.lead)).toBeNull();
  });

  it("KW1.5: email username, new passcode password with new-password", () => {
    openInvite();
    expect(field(EMAIL)).toHaveAttribute("type", "email");
    expect(field(EMAIL)).toHaveAttribute("autocomplete", "username");
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "password");
    expect(field(NEW_PASSCODE)).toHaveAttribute("autocomplete", "new-password");
  });

  it("the switch goes back to sign in", () => {
    openInvite();
    press(copy.invite.switch);
    expect(screen.getByText(copy.signIn.lead)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.signIn.button })).toBeInTheDocument();
  });

  it("Show passcode shows and hides only the new passcode", () => {
    openInvite();
    const emailType = field(EMAIL).type;
    const codeType = field(INVITE_CODE).type;
    const control = screen.getByText(copy.invite.showPasscode);
    fireEvent.click(control);
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "text");
    expect(field(EMAIL).type).toBe(emailType);
    expect(field(INVITE_CODE).type).toBe(codeType);
    fireEvent.click(control);
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "password");
    expect(field(EMAIL).type).toBe(emailType);
    expect(field(INVITE_CODE).type).toBe(codeType);
  });
});

describe("invite messages from their real triggers", () => {
  const empties: [string, string, Partial<Record<"email" | "code" | "passcode", string>>][] = [
    ["emailEmpty", copy.messages.emailEmpty, { email: "" }],
    ["codeEmpty", copy.messages.codeEmpty, { code: "" }],
    ["passcodeShort (empty)", copy.messages.passcodeShort, { passcode: "" }],
    ["passcodeShort (11 characters)", copy.messages.passcodeShort, { passcode: generated(11) }],
  ];

  it.each(empties)("%s: the message shows and nothing is sent", async (_n, text, over) => {
    const calls = stubFetch(() => signedIn());
    openInvite();
    fillInvite(over);
    press(copy.invite.button);
    await expectMessage(text);
    expect(calls).toHaveLength(0);
  });

  it("a passcode of exactly 12 characters is sent", async () => {
    const calls = stubFetch((call) => (call.path === "/auth/me" ? me(ADA) : signedIn()));
    openInvite();
    fillInvite({ passcode: generated(12) });
    press(copy.invite.button);
    await waitFor(() => {
      expect(posts(calls)).toHaveLength(1);
    });
  });

  const refusals: [string, string, number, unknown][] = [
    ["invite401", copy.messages.invite401, 401, { error: "invite not recognised" }],
    ["422 too short", copy.messages.passcodeShort, 422, { error: "passcode too short" }],
    ["422 too long", copy.messages.passcodeLong, 422, { error: "passcode too long" }],
    ["locked429", copy.messages.locked429, 429, { error: "locked" }],
    ["busy429", copy.messages.busy429, 429, { error: "busy" }],
    ["forbidden403", copy.messages.forbidden403, 403, { error: "forbidden" }],
    ["unreachable (500)", copy.messages.unreachable, 500, { error: "boom" }],
    ["unreachable (400)", copy.messages.unreachable, 400, { error: "bad request" }],
  ];

  it.each(refusals)(
    "%s: shows its words; one alert; passcode emptied, email and code kept; /auth/me not asked",
    async (_n, text, status, body) => {
      const calls = stubFetch(() => reply(status, body));
      const onSignedIn = vi.fn();
      render(<SignInPanel onSignedIn={onSignedIn} />);
      press(copy.signIn.switch);
      const { email, code } = fillInvite();
      press(copy.invite.button);
      await expectMessage(text);
      expect(posts(calls)).toHaveLength(1);
      expect(field(NEW_PASSCODE).value).toBe("");
      expect(field(EMAIL).value).toBe(email);
      expect(field(INVITE_CODE).value).toBe(code);
      expect(calls.filter((call) => call.path === "/auth/me")).toHaveLength(0);
      expect(onSignedIn).not.toHaveBeenCalled();
    },
  );

  it("returns focus to the invite code after a refused code", async () => {
    stubFetch(() => reply(401, { error: "invite not recognised" }));
    openInvite();
    fillInvite();
    press(copy.invite.button);

    await expectMessage(copy.messages.invite401);
    expect(field(INVITE_CODE)).toHaveFocus();
  });

  it("unreachable: a 502 reply with an HTML body shows its words", async () => {
    const calls = stubFetch(
      () =>
        new Response("<html><body>Bad gateway</body></html>", {
          status: 502,
          headers: { "content-type": "text/html" },
        }),
    );
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    press(copy.signIn.switch);
    const { email, code } = fillInvite();
    press(copy.invite.button);
    await expectMessage(copy.messages.unreachable);
    expect(field(NEW_PASSCODE).value).toBe("");
    expect(field(EMAIL).value).toBe(email);
    expect(field(INVITE_CODE).value).toBe(code);
    expect(calls.filter((call) => call.path === "/auth/me")).toHaveLength(0);
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("unreachable: a request that gets no reply shows its words", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("network"))),
    );
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    press(copy.signIn.switch);
    const { email, code, passcode } = fillInvite();
    press(copy.invite.button);
    await expectMessage(copy.messages.unreachable);
    expect(field(EMAIL).value).toBe(email);
    expect(field(INVITE_CODE).value).toBe(code);
    expect(field(NEW_PASSCODE).value).toBe(passcode);
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("cookieNotKept: signed in but /auth/me shows no account", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(null) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    press(copy.signIn.switch);
    fillInvite();
    press(copy.invite.button);
    await expectMessage(copy.messages.cookieNotKept);
    expect(onSignedIn).not.toHaveBeenCalled();
  });
});

describe("the invite request and the hand-off", () => {
  it("invite posts exactly {email, code, passcode} to /auth/invite", async () => {
    const calls = stubFetch((call) => (call.path === "/auth/me" ? me(ADA) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    press(copy.signIn.switch);
    const values = fillInvite();
    press(copy.invite.button);
    await waitFor(() => {
      expect(onSignedIn).toHaveBeenCalledTimes(1);
    });
    expect(calls[0]).toMatchObject({ path: "/auth/invite", method: "POST" });
    expect(calls[0]?.body).toEqual(values);
    expect(calls[0]?.contentType).toContain("application/json");
  });
});

describe("waiting", () => {
  it("invite: shows its waiting words, disables the button, and a second press sends nothing", async () => {
    await expectWaitingRound({
      start: () => {
        openInvite();
        fillInvite();
        press(copy.invite.button);
      },
      waiting: copy.invite.waiting,
      idle: copy.invite.button,
      refusalBody: "invite not recognised",
      refusalWords: copy.messages.invite401,
    });
  });
});
