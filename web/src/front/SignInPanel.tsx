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

function refusalWords(
  invite: boolean,
  { status, error }: Refusal,
): { words: string; invalidField: Field | null } {
  if (status === 401) {
    return invite
      ? { words: WORDS.invite401, invalidField: "code" }
      : { words: WORDS.signIn401, invalidField: "passcode" };
  }
  if (status === 403) return { words: WORDS.forbidden403, invalidField: null };
  if (status === 429) {
    return { words: error === "locked" ? WORDS.locked429 : WORDS.busy429, invalidField: null };
  }
  if (invite && status === 422) {
    if (error === "passcode too short") {
      return { words: WORDS.passcodeShort, invalidField: "passcode" };
    }
    if (error === "passcode too long") {
      return { words: WORDS.passcodeLong, invalidField: "passcode" };
    }
  }
  return { words: WORDS.unreachable, invalidField: null };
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
  // The field the message is about: set only for a typing problem or a 401/422 refusal.
  const [invalid, setInvalid] = useState<Field | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);

  const change = (field: keyof Entry) => (event: ChangeEvent<HTMLInputElement>) => {
    const { value } = event.currentTarget;
    setEntry((now) => ({ ...now, [field]: value }));
  };

  // An emptied passcode is also a hidden one: what is typed next never shows by itself.
  const emptyPasscode = () => {
    setEntry((now) => ({ ...now, passcode: "" }));
    setReveal(false);
  };
  const openForm = (toInvite: boolean) => {
    setInvite(toInvite);
    setEntry((now) => ({ ...now, code: "" }));
    emptyPasscode();
  };
  // Every ending that stays on the page: draw the screen as it will stay, then move the focus.
  const settle = (
    words: string,
    focus: Field | "submit",
    change?: () => void,
    mark: Field | null = null,
  ) => {
    flushSync(() => {
      change?.();
      setMessage(words);
      setInvalid(mark);
      setBusy(false);
    });
    inFlight.current = false;
    document.getElementById(`front-${focus}`)?.focus();
  };

  const switchMode = () => {
    if (inFlight.current) return;
    flushSync(() => {
      openForm(!invite);
      setMessage(null);
      setInvalid(null);
    });
    // Start the newly opened form at its heading, even if the old form scrolled.
    if (window.scrollY > 0) window.scrollTo({ top: 0, behavior: "auto" });
    const email = document.getElementById("front-email");
    if (!email) return;
    const { top, bottom } = email.getBoundingClientRect();
    email.focus({ preventScroll: top >= 0 && bottom <= window.innerHeight });
  };

  const submit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (inFlight.current) return;
    const problem = firstProblem(invite, entry);
    if (problem) {
      settle(problem.words, problem.field, undefined, problem.field);
      return;
    }
    inFlight.current = true;
    setBusy(true);
    setMessage(null);
    setInvalid(null);
    const email = entry.email.trim();
    const reply = invite
      ? await redeemInvite(email, entry.code.trim(), entry.passcode)
      : await signIn(email, entry.passcode);
    if (reply.kind === "no-reply") {
      settle(WORDS.unreachable, "submit");
    } else if (reply.kind === "refused") {
      // Past this point the passcode has done its job, whatever comes next.
      const { words, invalidField } = refusalWords(invite, reply);
      settle(words, invalidField ?? "passcode", emptyPasscode, invalidField);
    } else {
      emptyPasscode();
      const confirmed = await confirmAccount();
      if (confirmed === "account") {
        onSignedIn();
        return;
      }
      settle(confirmed === "none" ? WORDS.cookieNotKept : WORDS.unreachable, "passcode", () => {
        openForm(false);
      });
    }
  };

  const isInvalid = (field: Field) => Boolean(message) && invalid === field;
  const describedBy = (field: Field, hint?: string) => {
    const ids = [hint, isInvalid(field) ? "front-alert" : undefined].filter(Boolean);
    return ids.length > 0 ? ids.join(" ") : undefined;
  };

  const passcodeInput = (
    <input
      id="front-passcode"
      key={invite ? "new" : "current"}
      type={invite && reveal ? "text" : "password"}
      autoComplete={invite ? "new-password" : "current-password"}
      aria-invalid={isInvalid("passcode") || undefined}
      aria-describedby={describedBy("passcode", invite ? "front-hint" : undefined)}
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
          id="front-email"
          type="email"
          autoComplete="username"
          aria-invalid={isInvalid("email") || undefined}
          aria-describedby={describedBy("email")}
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
            id="front-code"
            type="text"
            autoComplete="off"
            aria-invalid={isInvalid("code") || undefined}
            aria-describedby={describedBy("code")}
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
        <p id="front-alert" role="alert" className="alert">
          {message}
        </p>
      )}
      <button id="front-submit" type="submit" className="primary" disabled={busy}>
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
