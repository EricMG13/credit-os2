// Behaviour of the sign-in panel that the answer key does not cover. Words come from the frozen key.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import copy from "./keys/panel-copy.json";
import {
  ADA,
  EMAIL,
  PASSCODE,
  address,
  expectMessage,
  field,
  fill,
  fillSignIn,
  generated,
  me,
  press,
  registerCleanup,
  reply,
  signedIn,
  stubFetch,
} from "./panelKey";
import { SignInPanel } from "./SignInPanel";

registerCleanup();

describe("while a request is in flight", () => {
  it("the fields cannot be edited, so a reply never wipes new typing, and are writable again after", async () => {
    let release: () => void = () => undefined;
    stubFetch(
      () =>
        new Promise<Response>((resolve) => {
          release = () => {
            resolve(reply(401, {}));
          };
        }),
    );
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await screen.findByRole("button", { name: copy.signIn.waiting });
    expect(field(EMAIL)).toHaveAttribute("readonly");
    expect(field(PASSCODE)).toHaveAttribute("readonly");
    release();
    await expectMessage(copy.messages.signIn401);
    expect(field(EMAIL)).not.toHaveAttribute("readonly");
    expect(field(PASSCODE)).not.toHaveAttribute("readonly");
  });
});

// Signs in, and returns what the passcode field looked like each time it took the focus.
async function signInWatching(words: string) {
  render(<SignInPanel onSignedIn={vi.fn()} />);
  fillSignIn();
  const seen: { readOnly: boolean; value: string }[] = [];
  field(PASSCODE).addEventListener("focus", (event) => {
    const { readOnly, value } = event.currentTarget as HTMLInputElement;
    seen.push({ readOnly, value });
  });
  press(copy.signIn.button);
  await expectMessage(words);
  return seen;
}

describe("focus follows the message", () => {
  it("a missing email puts the focus in the email field", async () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fill(PASSCODE, "not-a-real-passcode");
    press(copy.signIn.button);
    await expectMessage(copy.messages.emailEmpty);
    expect(field(EMAIL)).toHaveFocus();
  });

  it("a missing passcode puts the focus in the passcode field", async () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fill(EMAIL, address());
    press(copy.signIn.button);
    await expectMessage(copy.messages.passcodeEmpty);
    expect(field(PASSCODE)).toHaveFocus();
  });

  it("after a refusal the focus is in the emptied passcode field", async () => {
    stubFetch(() => reply(401, { error: "not recognised" }));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.signIn401);
    expect(field(PASSCODE).value).toBe("");
    await waitFor(() => {
      expect(field(PASSCODE)).toHaveFocus();
    });
  });

  it("the passcode field is settled (empty, writable) when it takes the focus after a refusal", async () => {
    stubFetch(() => reply(401, { error: "not recognised" }));
    const seen = await signInWatching(copy.messages.signIn401);
    await waitFor(() => {
      expect(field(PASSCODE)).toHaveFocus();
    });
    expect(seen.at(-1)).toEqual({ readOnly: false, value: "" });
  });

  it("the same after a reply of /auth/me that is not an account", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(null) : signedIn()));
    const seen = await signInWatching(copy.messages.cookieNotKept);
    expect(seen.at(-1)).toEqual({ readOnly: false, value: "" });
  });

  it("no reply at all moves no focus", async () => {
    stubFetch(() => Promise.reject(new TypeError("offline")));
    expect(await signInWatching(copy.messages.unreachable)).toEqual([]);
  });
});

describe("what /auth/me says after a 200", () => {
  it("a 200 with no account member at all is not the cookie message", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? reply(200, {}) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.unreachable);
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("an account member that is null is the cookie message", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(null) : signedIn()));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.cookieNotKept);
  });

  it("an account member that is an object signs in", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(ADA) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await waitFor(() => {
      expect(onSignedIn).toHaveBeenCalledTimes(1);
    });
  });
});

describe("the fields", () => {
  it("the email and the passcode switch off capitals and correction", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    for (const label of [EMAIL, PASSCODE]) {
      expect(field(label)).toHaveAttribute("autocapitalize", "off");
      expect(field(label)).toHaveAttribute("autocorrect", "off");
    }
  });
});

const [, INVITE_CODE, NEW_PASSCODE] = copy.invite.fields as [string, string, string];

function openInvite() {
  render(<SignInPanel onSignedIn={vi.fn()} />);
  press(copy.signIn.switch);
}

describe("the invite form", () => {
  it("the switch does nothing once a request has started, even in the same batch", async () => {
    stubFetch(() => new Promise<Response>(() => undefined));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    const form = screen.getByRole("button", { name: copy.signIn.button }).closest("form");
    const toInvite = screen.getByRole("button", { name: copy.signIn.switch });
    await act(async () => {
      if (form) fireEvent.submit(form);
      // Nothing has been drawn since the submit: the switch is still enabled on screen.
      fireEvent.click(toInvite);
      await Promise.resolve();
    });
    expect(screen.queryByText(copy.invite.lead)).toBeNull();
    expect(screen.getByRole("button", { name: copy.signIn.waiting })).toBeDisabled();
  });

  it("any 422 other than too short or too long is the could-not-be-reached words", async () => {
    stubFetch(() => reply(422, { error: "something else" }));
    openInvite();
    fill(EMAIL, address());
    fill(INVITE_CODE, "ABCD-EFGH-JKLM");
    fill(NEW_PASSCODE, generated(16));
    press(copy.invite.button);
    await expectMessage(copy.messages.unreachable);
  });

  it("the code and new passcode fields switch off capitals and correction", () => {
    openInvite();
    for (const label of [INVITE_CODE, NEW_PASSCODE]) {
      expect(field(label)).toHaveAttribute("autocapitalize", "off");
      expect(field(label)).toHaveAttribute("autocorrect", "off");
    }
  });

  it("the passcode field is a new element in each mode", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    const signInField = field(PASSCODE);
    press(copy.signIn.switch);
    expect(field(NEW_PASSCODE)).not.toBe(signInField);
    expect(signInField.isConnected).toBe(false);
  });

  it("Show passcode sits in one row with the input, and only in invite mode", () => {
    render(<SignInPanel onSignedIn={vi.fn()} />);
    expect(field(PASSCODE).closest(".row")).toBeNull();
    press(copy.signIn.switch);
    const row = field(NEW_PASSCODE).closest(".row");
    expect(row).not.toBeNull();
    expect(row?.contains(screen.getByText(copy.invite.showPasscode))).toBe(true);
  });

  it("a missing invite code gets the focus; a short passcode gets the focus", async () => {
    openInvite();
    fill(EMAIL, address());
    fill(NEW_PASSCODE, generated(16));
    press(copy.invite.button);
    await expectMessage(copy.messages.codeEmpty);
    expect(field(INVITE_CODE)).toHaveFocus();
    fill(INVITE_CODE, "ABCD-EFGH-JKLM");
    fill(NEW_PASSCODE, generated(5));
    press(copy.invite.button);
    await expectMessage(copy.messages.passcodeShort);
    expect(field(NEW_PASSCODE)).toHaveFocus();
  });

  it("the fields are read-only while the invite is sent, and writable again after", async () => {
    let release: () => void = () => undefined;
    stubFetch(
      () =>
        new Promise<Response>((resolve) => {
          release = () => {
            resolve(reply(401, {}));
          };
        }),
    );
    openInvite();
    fill(EMAIL, address());
    fill(INVITE_CODE, "ABCD-EFGH-JKLM");
    fill(NEW_PASSCODE, generated(16));
    press(copy.invite.button);
    await screen.findByRole("button", { name: copy.invite.waiting });
    for (const label of copy.invite.fields) expect(field(label)).toHaveAttribute("readonly");
    release();
    await expectMessage(copy.messages.invite401);
    for (const label of copy.invite.fields) expect(field(label)).not.toHaveAttribute("readonly");
  });

  it("the new passcode field is settled (empty, writable) when it takes the focus after a refusal", async () => {
    stubFetch(() => reply(401, {}));
    openInvite();
    fill(EMAIL, address());
    fill(INVITE_CODE, "ABCD-EFGH-JKLM");
    fill(NEW_PASSCODE, generated(16));
    const seen: { readOnly: boolean; value: string }[] = [];
    field(NEW_PASSCODE).addEventListener("focus", (event) => {
      const { readOnly, value } = event.currentTarget as HTMLInputElement;
      seen.push({ readOnly, value });
    });
    press(copy.invite.button);
    await expectMessage(copy.messages.invite401);
    await waitFor(() => {
      expect(field(NEW_PASSCODE)).toHaveFocus();
    });
    expect(seen.at(-1)).toEqual({ readOnly: false, value: "" });
  });
});
