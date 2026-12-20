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

  it("no reply at all leaves the passcode alone and puts the focus on the submit button", async () => {
    stubFetch(() => Promise.reject(new TypeError("offline")));
    expect(await signInWatching(copy.messages.unreachable)).toEqual([]);
    expect(screen.getByRole("button", { name: copy.signIn.button })).toHaveFocus();
    expect(field(PASSCODE)).not.toHaveFocus();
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

  it("a 201 from /auth/me, even with an account, is not an answer", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? reply(201, { account: ADA }) : signedIn()));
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

  it("settles the passcode before focusing the refused invite code", async () => {
    stubFetch(() => reply(401, {}));
    openInviteWithShow();
    const seen: { readOnly: boolean; type: string; value: string }[] = [];
    field(INVITE_CODE).addEventListener("focus", () => {
      const { readOnly, type, value } = field(NEW_PASSCODE);
      seen.push({ readOnly, type, value });
    });
    press(copy.invite.button);
    await expectMessage(copy.messages.invite401);
    await waitFor(() => {
      expect(field(INVITE_CODE)).toHaveFocus();
    });
    expect(seen).toEqual([{ readOnly: false, type: "password", value: "" }]);
  });
});

// A fetch that keeps what each call was given, for what the key's stub does not hand on.
function watchFetch(handler: (path: string) => Response | Promise<Response>) {
  const inits: { path: string; init: RequestInit | undefined }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      inits.push({ path: input, init });
      return Promise.resolve(handler(input));
    }),
  );
  return inits;
}

function openInviteWithShow() {
  openInvite();
  fill(EMAIL, address());
  fill(INVITE_CODE, "ABCD-EFGH-JKLM");
  fill(NEW_PASSCODE, generated(16));
  press(copy.invite.showPasscode);
  expect(field(NEW_PASSCODE)).toHaveAttribute("type", "text");
}

describe("an invite that is not confirmed returns to the sign-in form", () => {
  const endings: [string, (path: string) => Response | Promise<Response>][] = [
    ["an account of null", (path) => (path === "/auth/me" ? me(null) : signedIn())],
    [
      "a request that fails",
      (path) => (path === "/auth/me" ? Promise.reject(new TypeError("offline")) : signedIn()),
    ],
    ["a 500", (path) => (path === "/auth/me" ? reply(500, {}) : signedIn())],
  ];
  it.each(endings)("%s", async (ending, handler) => {
    watchFetch(handler);
    openInviteWithShow();
    const typed = field(EMAIL).value;
    press(copy.invite.button);
    await waitFor(() => {
      expect(screen.getByText(copy.signIn.lead)).toBeInTheDocument();
    });
    expect(screen.getByRole("alert").textContent).toBe(
      ending === "an account of null" ? copy.messages.cookieNotKept : copy.messages.unreachable,
    );
    expect(field(EMAIL).value).toBe(typed);
    expect(field(PASSCODE).value).toBe("");
    await waitFor(() => {
      expect(field(PASSCODE)).toHaveFocus();
    });
    press(copy.signIn.switch);
    expect(field(INVITE_CODE).value).toBe("");
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "password");
  });
});

describe("a refused invite hides the passcode again", () => {
  it("the new passcode field is a password field after a 401 with Show on", async () => {
    stubFetch(() => reply(401, {}));
    openInviteWithShow();
    press(copy.invite.button);
    await expectMessage(copy.messages.invite401);
    expect(field(NEW_PASSCODE)).toHaveAttribute("type", "password");
    expect(field(NEW_PASSCODE).value).toBe("");
  });
});

describe("a reply is waited for 75 seconds at most", () => {
  const WAIT = 75_000;
  // Calls to AbortSignal.timeout hand back controllers the test can fire; fetch rejects on abort.
  function hangUntilAbort(hang: (path: string) => boolean) {
    const controllers: AbortController[] = [];
    const waits: number[] = [];
    vi.spyOn(AbortSignal, "timeout").mockImplementation((ms: number) => {
      waits.push(ms);
      const controller = new AbortController();
      controllers.push(controller);
      return controller.signal;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (input: string, init?: RequestInit) =>
          new Promise<Response>((resolve, reject) => {
            if (!hang(input)) {
              resolve(signedIn());
              return;
            }
            init?.signal?.addEventListener("abort", () => {
              reject(new DOMException("timed out", "TimeoutError"));
            });
          }),
      ),
    );
    return { controllers, waits };
  }

  it.each([
    ["/auth/sign-in", copy.messages.unreachable],
    ["/auth/me", copy.messages.unreachable],
  ])("the request to %s gives up and the page words it as unreachable", async (path, words) => {
    const { controllers, waits } = hangUntilAbort((asked) => asked === path);
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await screen.findByRole("button", { name: copy.signIn.waiting });
    await waitFor(() => {
      expect(controllers.length).toBe(path === "/auth/me" ? 2 : 1);
    });
    controllers.at(-1)?.abort();
    await expectMessage(words);
    expect(waits).toEqual(path === "/auth/me" ? [WAIT, WAIT] : [WAIT]);
    expect(screen.getByRole("button", { name: copy.signIn.button })).toBeEnabled();
  });
});

describe("a reply that is not a plain 200 is not a sign-in", () => {
  it.each([201, 202])(
    "a %i from the post is unreachable and /auth/me is never asked",
    async (status) => {
      const inits = watchFetch(() => reply(status, {}));
      const onSignedIn = vi.fn();
      render(<SignInPanel onSignedIn={onSignedIn} />);
      fillSignIn();
      press(copy.signIn.button);
      await expectMessage(copy.messages.unreachable);
      expect(inits.map((one) => one.path)).toEqual(["/auth/sign-in"]);
      expect(onSignedIn).not.toHaveBeenCalled();
    },
  );

  it("a list as the account is unreachable, not a sign-in", async () => {
    watchFetch((path) => (path === "/auth/me" ? reply(200, { account: [] }) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.unreachable);
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("every request refuses a redirect", async () => {
    const inits = watchFetch((path) => (path === "/auth/me" ? me(ADA) : signedIn()));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await waitFor(() => {
      expect(inits).toHaveLength(2);
    });
    expect(inits.map((one) => one.init?.redirect)).toEqual(["error", "error"]);
  });
});

describe("after the account is confirmed", () => {
  it("the panel stays mounted with its button waiting and disabled", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(ADA) : signedIn()));
    const onSignedIn = vi.fn();
    render(<SignInPanel onSignedIn={onSignedIn} />);
    fillSignIn();
    press(copy.signIn.button);
    await waitFor(() => {
      expect(onSignedIn).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByRole("button", { name: copy.signIn.waiting })).toBeDisabled();
  });
});

const describedBy = (input: HTMLElement) =>
  (input.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);

describe("M2 invalid state coverage (B07-F13)", () => {
  it.each([
    ["passcode too short", copy.messages.passcodeShort],
    ["passcode too long", copy.messages.passcodeLong],
  ])("invite 422 (%s) marks New passcode invalid and focuses it", async (error, words) => {
    stubFetch(() => reply(422, { error }));
    openInvite();
    fill(EMAIL, address());
    fill(INVITE_CODE, "ABCD-EFGH-JKLM");
    fill(NEW_PASSCODE, generated(16));
    press(copy.invite.button);
    await expectMessage(words);
    const passcode = field(NEW_PASSCODE);
    expect(passcode).toHaveFocus();
    expect(passcode).toHaveAttribute("aria-invalid", "true");
    expect(describedBy(passcode)).toEqual(expect.arrayContaining(["front-hint", "front-alert"]));
    for (const label of [EMAIL, INVITE_CODE]) {
      expect(field(label)).not.toHaveAttribute("aria-invalid");
      expect(describedBy(field(label))).not.toContain("front-alert");
    }
  });

  it(
    "invite 422 with unrecognised error shows unreachable without marking any field invalid",
    async () => {
      stubFetch(() => reply(422, { error: "other" }));
      openInvite();
      fill(EMAIL, address());
      fill(INVITE_CODE, "ABCD-EFGH-JKLM");
      fill(NEW_PASSCODE, generated(16));
      press(copy.invite.button);
      await expectMessage(copy.messages.unreachable);
      for (const label of [EMAIL, INVITE_CODE, NEW_PASSCODE]) {
        expect(field(label)).not.toHaveAttribute("aria-invalid");
        expect(describedBy(field(label))).not.toContain("front-alert");
      }
    },
  );

  it("403 refusal sets no aria-invalid and links no input to the alert", async () => {
    stubFetch(() => reply(403, { error: "forbidden" }));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.forbidden403);
    expect(field(PASSCODE)).toHaveFocus();
    for (const label of [EMAIL, PASSCODE]) {
      expect(field(label)).not.toHaveAttribute("aria-invalid");
      expect(describedBy(field(label))).not.toContain("front-alert");
    }
  });

  it("no-reply sets no aria-invalid and focuses the submit button", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("network"))),
    );
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.unreachable);
    expect(screen.getByRole("button", { name: copy.signIn.button })).toHaveFocus();
    for (const label of [EMAIL, PASSCODE]) {
      expect(field(label)).not.toHaveAttribute("aria-invalid");
      expect(describedBy(field(label))).not.toContain("front-alert");
    }
  });

  it("cookieNotKept sets no aria-invalid and focuses Passcode", async () => {
    stubFetch((call) => (call.path === "/auth/me" ? me(null) : signedIn()));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.cookieNotKept);
    expect(field(PASSCODE)).toHaveFocus();
    for (const label of [EMAIL, PASSCODE]) {
      expect(field(label)).not.toHaveAttribute("aria-invalid");
      expect(describedBy(field(label))).not.toContain("front-alert");
    }
  });
});
