import { useRef, useState, type ChangeEvent, type SyntheticEvent } from "react";
import { flushSync } from "react-dom";
import { confirmAccount, signIn, type PostReply } from "./api";

const WORDS = {
  emailEmpty: "Enter your work email.",
  passcodeEmpty: "Enter your passcode.",
  signIn401:
    "That email and passcode do not match. If you were given an invite code, choose “I have an invite”.",
  locked429: "Too many attempts. Wait an hour, or ask your administrator for a new invite.",
  busy429: "Sign-in is busy. Try again in a minute.",
  forbidden403: "Open Credit OS at its own address and try again.",
  unreachable: "Credit OS could not be reached. Check your connection and try again.",
  cookieNotKept:
    "Your browser did not keep the sign-in. Allow cookies for this address, then try again.",
};

type Refusal = Extract<PostReply, { kind: "refused" }>;

function refusalWords({ status, error }: Refusal): string {
  if (status === 401) return WORDS.signIn401;
  if (status === 403) return WORDS.forbidden403;
  if (status === 429) return error === "locked" ? WORDS.locked429 : WORDS.busy429;
  return WORDS.unreachable;
}

interface Entry {
  email: string;
  passcode: string;
}

interface PanelProps {
  // Called once the account is confirmed: the one place the page's way out hooks in.
  onSignedIn: () => void;
}

export function SignInPanel({ onSignedIn }: PanelProps) {
  const [entry, setEntry] = useState<Entry>({ email: "", passcode: "" });
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const emailField = useRef<HTMLInputElement>(null);
  const passcodeField = useRef<HTMLInputElement>(null);

  const change = (field: keyof Entry) => (event: ChangeEvent<HTMLInputElement>) => {
    const { value } = event.currentTarget;
    setEntry((now) => ({ ...now, [field]: value }));
  };

  // Draw the screen as it will stay, then move the focus: never while read-only or still holding
  // the refused passcode.
  const settle = (words: string, field: HTMLInputElement | null, clearPasscode: boolean) => {
    flushSync(() => {
      if (clearPasscode) setEntry((now) => ({ ...now, passcode: "" }));
      setMessage(words);
      setBusy(false);
    });
    inFlight.current = false;
    field?.focus();
  };

  const submit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (inFlight.current) return;
    const email = entry.email.trim();
    if (email === "") {
      settle(WORDS.emailEmpty, emailField.current, false);
      return;
    }
    if (entry.passcode === "") {
      settle(WORDS.passcodeEmpty, passcodeField.current, false);
      return;
    }
    inFlight.current = true;
    setBusy(true);
    setMessage(null);
    const reply = await signIn(email, entry.passcode);
    if (reply.kind === "no-reply") {
      settle(WORDS.unreachable, null, false);
    } else if (reply.kind === "refused") {
      // Past this point the passcode has done its job, whatever comes next.
      settle(refusalWords(reply), passcodeField.current, true);
    } else {
      setEntry((now) => ({ ...now, passcode: "" }));
      const confirmed = await confirmAccount();
      if (confirmed === "account") {
        onSignedIn();
        return;
      }
      settle(
        confirmed === "none" ? WORDS.cookieNotKept : WORDS.unreachable,
        passcodeField.current,
        true,
      );
    }
  };

  return (
    <form className="form" noValidate onSubmit={(event) => void submit(event)}>
      <h1>Credit OS</h1>
      <p className="lead">Sign in to your credit workspace.</p>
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
      <div className="field">
        <label htmlFor="front-passcode">Passcode</label>
        <input
          ref={passcodeField}
          id="front-passcode"
          type="password"
          autoComplete="current-password"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          readOnly={busy}
          value={entry.passcode}
          onChange={change("passcode")}
        />
      </div>
      {message && (
        <p role="alert" className="alert">
          {message}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
