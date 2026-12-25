import { useEffect, useId, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { InlineLimitation } from "../../clean-sheet/Limitations";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { readSession } from "./api";
import { FileBadges } from "./AttachFile";
import { MessageList } from "./MessageList";
import { IQ_OFF_TITLE, iqOffReason, isFailure, isPageMissingFailure } from "./refusals";

type ReadReply = Awaited<ReturnType<typeof readSession>>;
const INPUT_CLS =
  "w-full rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-2 text-body text-[var(--cs-ink)]";

export function AdminRead(p: { sessionId: string; readOnly?: boolean }) {
  const { sessionId, readOnly = false } = p;
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [loaded, setLoaded] = useState<ReadReply | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [iqOff, setIqOff] = useState<{ reason?: string } | null>(null);
  const epochRef = useRef(0);
  useEffect(() => {
    return () => {
      epochRef.current += 1;
    };
  }, [sessionId]);
  const baseId = useId();

  async function submitRead() {
    const trimmed = reason.trim();
    if (!trimmed || submitting) return;
    const token = epochRef.current;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const reply = await readSession(sessionId, trimmed);
      if (epochRef.current === token) setLoaded(reply);
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      if (!isFailure(error)) {
        console.warn("IQ admin read failed", error);
        setErrorMessage("Could not load this chat.");
        return;
      }
      if (error.error === "iq_unavailable") setIqOff({ reason: error.reason });
      else if (isPageMissingFailure(error)) setNotFound(true);
      else setErrorMessage(error.message);
    } finally {
      if (epochRef.current === token) setSubmitting(false);
    }
  }

  if (notFound) return <PageNotFound readOnly={readOnly} />;
  const iqOffDetail = iqOff ? iqOffReason(iqOff.reason) : null;
  return (
    <div className="cs-ops-page mx-auto w-full max-w-4xl gap-6 p-6">
      <header className="cs-ops-header items-center">
        <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">IQ</h1>
        {loaded && (
          <div className="flex items-center gap-2">
            <Badge size="sm" color={loaded.label === "private" ? "warning" : "gray"}>
              {loaded.label === "private" ? "Private" : "Public"}
            </Badge>
            <Badge size="sm" color="gray">
              Read only
            </Badge>
          </div>
        )}
      </header>
      {iqOff !== null && (
        <section role="alert" aria-label="IQ unavailable" className="cs-ops-card">
          <p className="text-body font-semibold text-[var(--cs-ink)]">{IQ_OFF_TITLE}</p>
          {iqOffDetail && <p className="mt-1 text-small text-text-small-strong">{iqOffDetail}</p>}
        </section>
      )}
      {iqOff === null && loaded !== null && (
        <>
          <InlineLimitation role="status" ariaLabel="Audit read notice">
            This read has been logged for the chat owner. The application disables copy, export,
            retry, and other chat actions in this audit view.
          </InlineLimitation>
          {loaded.messages.length > 0 ? (
            <MessageList messages={loaded.messages} viewMode="admin-audit" />
          ) : (
            <p className="text-small text-text-small-strong">No messages in this chat.</p>
          )}
          {loaded.files.length > 0 && (
            <section aria-labelledby={`${baseId}-f`} className="cs-ops-card flex flex-col gap-2">
              <h2 id={`${baseId}-f`} className="text-h4 font-semibold text-[var(--cs-ink)]">
                Attached files
              </h2>
              <ul className="flex flex-col gap-1.5">
                {loaded.files.map((file) => (
                  <li key={file.id} className="flex flex-wrap items-center gap-2 text-small">
                    <FileBadges file={file} />
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
      {iqOff === null && loaded === null && (
        <form
          className="cs-ops-card flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void submitRead();
          }}
        >
          <p id={`${baseId}-audit`} className="text-small text-text-small-strong">
            Your name, the time of this read, and the reason you enter will be logged for the chat
            owner. The transcript opens in read-only audit mode.
          </p>
          <label htmlFor={`${baseId}-r`} className="text-sm font-medium text-[var(--cs-ink)]">
            Reason to read this chat
          </label>
          <input
            id={`${baseId}-r`}
            aria-describedby={`${baseId}-audit`}
            type="text"
            value={reason}
            disabled={submitting}
            placeholder="Enter a reason to log this read…"
            className={INPUT_CLS}
            onChange={(e) => {
              setReason(e.target.value);
              setErrorMessage(null);
            }}
          />
          {errorMessage !== null && (
            <div role="alert" className="text-small text-[var(--color-error-text)]">
              {errorMessage}
            </div>
          )}
          <div className="flex justify-end">
            <Button type="submit" isDisabled={submitting || reason.trim() === ""}>
              Read
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
