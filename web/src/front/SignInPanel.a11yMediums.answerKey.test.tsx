// Answer key M2 of the 2026-12-19 a11y Mediums (spec v2): a field-validation problem and a 401/422
// refusal mark the focused input invalid and link it to the alert; other endings do neither.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import copy from "./keys/panel-copy.json";
import {
  EMAIL,
  PASSCODE,
  address,
  expectMessage,
  field,
  fill,
  fillSignIn,
  generated,
  press,
  registerCleanup,
  reply,
  stubFetch,
} from "./panelKey";
import { SignInPanel } from "./SignInPanel";

registerCleanup();

const CODE = "Invite code";
const NEW_PASSCODE = "New passcode";

const describedBy = (input: HTMLElement) =>
  (input.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);

describe("M2 sign-in panel invalid state", () => {
  it("M2 a field-validation problem marks the focused input invalid and links it to the alert", async () => {
    stubFetch(() => reply(200, {}));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fill(PASSCODE, generated(16));
    press(copy.signIn.button);
    await expectMessage(copy.messages.emailEmpty);
    expect(screen.getByRole("alert")).toHaveAttribute("id", "front-alert");
    const email = field(EMAIL);
    expect(email).toHaveFocus();
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(describedBy(email)).toContain("front-alert");
    expect(field(PASSCODE)).not.toHaveAttribute("aria-invalid");
    expect(describedBy(field(PASSCODE))).not.toContain("front-alert");
  });

  it("M2 aria-invalid clears when the message clears", async () => {
    stubFetch(() => reply(200, {}));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fill(PASSCODE, generated(16));
    press(copy.signIn.button);
    await expectMessage(copy.messages.emailEmpty);
    expect(field(EMAIL)).toHaveAttribute("aria-invalid", "true");
    press(copy.signIn.switch);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(field(EMAIL)).not.toHaveAttribute("aria-invalid");
    expect(describedBy(field(EMAIL))).not.toContain("front-alert");
  });

  it("M2 a 401 refusal marks the passcode input invalid and links it to the alert", async () => {
    stubFetch(() => reply(401, { error: "not recognised" }));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.signIn401);
    expect(screen.getByRole("alert")).toHaveAttribute("id", "front-alert");
    const passcode = field(PASSCODE);
    expect(passcode).toHaveFocus();
    expect(passcode).toHaveAttribute("aria-invalid", "true");
    expect(describedBy(passcode)).toContain("front-alert");
    expect(field(EMAIL)).not.toHaveAttribute("aria-invalid");
  });

  it("M2 an invite 401 marks the invite code invalid; a short passcode keeps front-hint and adds front-alert", async () => {
    stubFetch(() => reply(401, { error: "not recognised" }));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    press(copy.signIn.switch);
    fill(EMAIL, address());
    fill(CODE, "ABCD-EFGH-IJKL");
    fill(NEW_PASSCODE, generated(5));
    press(copy.invite.button);
    await expectMessage(copy.messages.passcodeShort);
    const passcode = field(NEW_PASSCODE);
    expect(passcode).toHaveAttribute("aria-invalid", "true");
    expect(describedBy(passcode)).toEqual(expect.arrayContaining(["front-hint", "front-alert"]));
    expect(field(CODE)).not.toHaveAttribute("aria-invalid");

    fill(NEW_PASSCODE, generated(16));
    press(copy.invite.button);
    await expectMessage(copy.messages.invite401);
    const code = field(CODE);
    expect(code).toHaveFocus();
    expect(code).toHaveAttribute("aria-invalid", "true");
    expect(describedBy(code)).toContain("front-alert");
  });

  it("M2 a 429 refusal sets no aria-invalid and links nothing", async () => {
    stubFetch(() => reply(429, { error: "locked" }));
    render(<SignInPanel onSignedIn={vi.fn()} />);
    fillSignIn();
    press(copy.signIn.button);
    await expectMessage(copy.messages.locked429);
    expect(screen.getByRole("alert")).toHaveAttribute("id", "front-alert");
    for (const label of [EMAIL, PASSCODE]) {
      expect(field(label)).not.toHaveAttribute("aria-invalid");
      expect(describedBy(field(label))).not.toContain("front-alert");
    }
  });
});
