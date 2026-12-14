import { useRef, useState, type ChangeEvent, type SyntheticEvent } from "react";
import { flushSync } from "react-dom";
import { confirmAccount, redeemInvite, signIn, type PostReply } from "./api";

const MIN_PASSCODE = 12;
const MAX_PASSCODE = 1024;

const WORDS = {
  emailEmpty: "Enter your work email.",
  passcodeEmpty: "Enter your passcode.",
  codeEmpty: "Enter your invite code.",
  passcodeShort: "Choose a passcode of at least 12 characters.",
  passcodeLong: "That passcode is too long. Use at most 1,024 characters.",
  signIn401:
    "That email and passcode do not match. If you were given an invite code, choose “I have an invite”.",
  invite401:
    "That email and invite code do not match a current invite. A code lasts 7 days and works once. Ask your administrator for a new one.",
  locked429: "Too many attempts. Wait an hour, or ask your administrator for a new invite.",
  busy429: "Sign-in is busy. Try again in a minute.",
  forbidden403: "Open Credit OS at its own address and try again.",
  unreachable: "Credit OS could not be reached. Check your connection and try again.",
  cookieNotKept:
    "Your browser did not keep the sign-in. Allow cookies for this address, then try again.",
};

type Refusal = Extract<PostReply, { kind: "refused" }>;

function refusalWords(invite: boolean, { status, error }: Refusal): string {
  if (status === 401) return invite ? WORDS.invite401 : WORDS.signIn401;
  if (status === 403) return WORDS.forbidden403;
  if (status === 429) return error === "locked" ? WORDS.locked429 : WORDS.busy429;
  if (invite && status === 422) {
    if (error === "passcode too short") return WORDS.passcodeShort;
    if (error === "passcode too long") return WORDS.passcodeLong;
  }
  return WORDS.unreachable;
}

const characters = (text: string) => Array.from(text).length;

interface Entry {
  email: string;
  code: string;
  passcode: string;
}

type Field = "email" | "code" | "passcode";

interface Problem {
  words: string;
  field: Field;
}

// The first thing wrong with what was typed, in the order the fields are drawn; nothing is sent
// while one is.
function firstProblem(invite: boolean, { email, code, passcode }: Entry): Problem | null {
  if (email.trim() === "") return { words: WORDS.emailEmpty, field: "email" };
  if (!invite) return passcode === "" ? { words: WORDS.passcodeEmpty, field: "passcode" } : null;
  if (code.trim() === "") return { words: WORDS.codeEmpty, field: "code" };
  if (characters(passcode) < MIN_PASSCODE) return { words: WORDS.passcodeShort, field: "passcode" };
  return characters(passcode) > MAX_PASSCODE
    ? { words: WORDS.passcodeLong, field: "passcode" }
    : null;
}

interface PanelProps {
  // Called once the account is confirmed: the one place the page's way out hooks in.
  onSignedIn: () => void;
}

export function SignInPanel({ onSignedIn }: PanelProps) {
  const [invite, setInvite] = useState(false);
  const [entry, setEntry] = useState<Entry>({ email: "", code: "", passcode: "" });
  const [reveal, setReveal] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const emailField = useRef<HTMLInputElement>(null);
  const codeField = useRef<HTMLInputElement>(null);
  const passcodeField = useRef<HTMLInputElement>(null);

  const change = (field: keyof Entry) => (event: ChangeEvent<HTMLInputElement>) => {
    const { value } = event.currentTarget;
    setEntry((now) => ({ ...now, [field]: value }));
  };

  // Draw the screen as it will stay, then move the focus: never while read-only or still holding
  // the refused passcode.
  const settle = (words: string, field: Field | null, clearPasscode: boolean) => {
    flushSync(() => {
      if (clearPasscode) setEntry((now) => ({ ...now, passcode: "" }));
      setMessage(words);
      setBusy(false);
    });
    inFlight.current = false;
    if (field === "email") emailField.current?.focus();
    if (field === "code") codeField.current?.focus();
    if (field === "passcode") passcodeField.current?.focus();
  };

  const switchMode = () => {
    if (inFlight.current) return;
    setInvite(!invite);
    setEntry((now) => ({ email: now.email, code: "", passcode: "" }));
    setReveal(false);
    setMessage(null);
  };

  const submit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (inFlight.current) return;
    const problem = firstProblem(invite, entry);
    if (problem) {
      settle(problem.words, problem.field, false);
      return;
    }
    inFlight.current = true;
    setBusy(true);
    setMessage(null);
    const email = entry.email.trim();
    const reply = invite
      ? await redeemInvite(email, entry.code.trim(), entry.passcode)
      : await signIn(email, entry.passcode);
    if (reply.kind === "no-reply") {
      settle(WORDS.unreachable, null, false);
    } else if (reply.kind === "refused") {
      // Past this point the passcode has done its job, whatever comes next.
      settle(refusalWords(invite, reply), "passcode", true);
    } else {
      setEntry((now) => ({ ...now, passcode: "" }));
      const confirmed = await confirmAccount();
      if (confirmed === "account") {
        onSignedIn();
        return;
      }
      settle(confirmed === "none" ? WORDS.cookieNotKept : WORDS.unreachable, "passcode", true);
    }
  };

  const passcodeInput = (
    <input
      ref={passcodeField}
      id="front-passcode"
      key={invite ? "new" : "current"}
      type={invite && reveal ? "text" : "password"}
      autoComplete={invite ? "new-password" : "current-password"}
      aria-describedby={invite ? "front-hint" : undefined}
      autoCapitalize="off"
      autoCorrect="off"
      spellCheck={false}
      readOnly={busy}
      value={entry.passcode}
      onChange={change("passcode")}
    />
  );

  return (
    <form className="form" noValidate onSubmit={(event) => void submit(event)}>
      <h1>{invite ? "Set up your account" : "Credit OS"}</h1>
      <p className="lead">
        {invite
          ? "Enter the code your administrator gave you, then choose a passcode."
          : "Sign in to your credit workspace."}
      </p>
      <div className="field">
        <label htmlFor="front-email">Work email</label>
        <input
          ref={emailField}
          id="front-email"
          type="email"
          autoComplete="username"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          readOnly={busy}
          value={entry.email}
          onChange={change("email")}
        />
      </div>
      {invite && (
        <div className="field">
          <label htmlFor="front-code">Invite code</label>
          <input
            ref={codeField}
            id="front-code"
            type="text"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            placeholder="XXXX-XXXX-XXXX"
            readOnly={busy}
            value={entry.code}
            onChange={change("code")}
          />
        </div>
      )}
      <div className="field">
        <label htmlFor="front-passcode">{invite ? "New passcode" : "Passcode"}</label>
        {invite ? (
          <div className="row">
            {passcodeInput}
            <button
              type="button"
              className="show"
              aria-pressed={reveal}
              disabled={busy}
              onClick={() => {
                setReveal(!reveal);
              }}
            >
              Show passcode
            </button>
          </div>
        ) : (
          passcodeInput
        )}
        {invite && (
          <p id="front-hint" className="hint">
            At least 12 characters.
          </p>
        )}
      </div>
      {message && (
        <p role="alert" className="alert">
          {message}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy
          ? invite
            ? "Creating account…"
            : "Signing in…"
          : invite
            ? "Create account"
            : "Sign in"}
      </button>
      <button type="button" className="link" disabled={busy} onClick={switchMode}>
        {invite ? "Back to sign in" : "I have an invite"}
      </button>
    </form>
  );
}
