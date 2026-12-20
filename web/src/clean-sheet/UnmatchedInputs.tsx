import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { RequestError } from "../pages/connected/api";
import { readAccount } from "../pages/connected/account";
import {
  assignTopic,
  FIGURES_NOT_CHECKED,
  getUnmatched,
  IqRequestError,
  useIqInputs,
  type Refusal,
  type UnmatchedReply,
  type WriteFailure,
} from "../pages/connected/iq/api";
import {
  badCharacterSentence,
  checkText,
  SIGN_IN,
} from "../pages/connected/report/overview/analystView";
import { useResource } from "../pages/connected/useResource";

type Topic = UnmatchedReply["topics"][number];
type Issuer = UnmatchedReply["issuers"][number];
type Reply = UnmatchedReply | WriteFailure<never>;

const STALE_WRITE = "This changed elsewhere and has been reloaded";
const OFF = "Analyst inputs are off";
// The sentences of the spec's IQ-off table (section 7), by the reply's `reason`.
const OFF_SENTENCES: Record<string, string> = {
  not_this_build: `The analyst inputs store was not made by this build. ${OFF}`,
  unknown_version: `The analyst inputs store has a version this build does not know. ${OFF}`,
  not_private: `The analyst inputs folder or file is open to other users. ${OFF}`,
  cannot_open: `The analyst inputs store could not be opened. ${OFF}`,
};
// A network failure or a 5xx reply leaves the outcome unknown: the list is reloaded to show it.
const MOVE_UNCONFIRMED = "The move could not be confirmed. The list has been reloaded";
const MOVE_REFUSED = "The move could not be completed. Nothing was moved";

// What the page shows after a failed move, by `error` (the spec's 409 table, AR-3).
const MOVE_FAILURES: Record<Refusal["error"], string> = {
  private_case: MOVE_REFUSED,
  library_unavailable: "The library cannot be read right now. Nothing was saved",
  source_matched: "This topic already belongs to a current issuer. Nothing was moved",
  iq_unavailable: "Analyst inputs are switched off on this service. Nothing was saved",
};

const DATE = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "long",
  year: "numeric",
});
const dated = (at: string) => {
  const date = new Date(at);
  return Number.isFinite(date.getTime()) ? DATE.format(date) : at;
};

const FIELD =
  "min-h-10 w-full rounded-ds-sm border border-border-control bg-surface-card px-3 py-2 text-body text-text-primary outline-focus-ring focus-visible:outline-2";

const isFailure = (reply: Reply): reply is WriteFailure<never> => "error" in reply;

function offSentence(reason: string | undefined): string {
  return (
    (reason !== undefined && Object.hasOwn(OFF_SENTENCES, reason)
      ? OFF_SENTENCES[reason]
      : undefined) ?? OFF
  );
}

function pickerState(issuer: Issuer | undefined) {
  if (issuer === undefined) return "";
  const count = issuer.topic?.inputs ?? 0;
  return count > 0 ? `has analyst views · ${String(count)}` : "no analyst view yet";
}

function InputLine({ input }: { input: Topic["inputs"][number] }) {
  if (input.state === "withdrawn") {
    return (
      <li className="grid gap-0.5 text-small">
        <span className="font-medium text-text-primary">{input.author.name}</span>
        <span className="text-text-small-strong">
          <span>{dated(input.committedAt)}</span> · <span>Withdrawn</span>
        </span>
        {input.reason !== null && (
          <span className="wrap-anywhere">
            <span className="sr-only">Reason: </span>
            {input.reason}
          </span>
        )}
      </li>
    );
  }
  return (
    <li className="grid gap-0.5 text-small">
      <span className="font-medium text-text-primary">{input.author.name}</span>
      <span className="text-text-small-strong">{dated(input.committedAt)}</span>
      <span className="wrap-anywhere">{input.kind === "reviewed" ? "Reviewed" : input.text}</span>
      {input.kind !== "reviewed" && input.figuresUnchecked ? (
        <span className="text-caption text-text-small-strong">{FIGURES_NOT_CHECKED}</span>
      ) : null}
    </li>
  );
}

function MoveRow({
  topic,
  issuers,
  onMoved,
}: {
  topic: Topic;
  issuers: Issuer[];
  onMoved: (failure: string | null, reload: boolean) => void;
}) {
  const [run, setRun] = useState("");
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState(false);
  const stateId = `picker-state-${String(topic.id)}`;
  const target = issuers.find((issuer) => issuer.run === run);
  const reasonState = checkText(reason, 500);
  const needed = target === undefined || reasonState !== "ok";

  async function move() {
    if (target === undefined) return;
    setPending(true);
    const shared = { run: target.run, reason: reason.trim(), sourceRev: topic.rev };
    const to = target.topic;
    try {
      const reply = await assignTopic(topic.id, {
        ...shared,
        targetKey: target.key,
        ...(to === null
          ? { targetTopicId: null, targetRev: null }
          : { targetTopicId: to.id, targetRev: to.rev }),
      });
      if (!("error" in reply)) {
        onMoved(null, true);
        return;
      }
      if (reply.error === "revision_conflict") {
        onMoved(STALE_WRITE, true);
        return;
      }
      onMoved(MOVE_FAILURES[reply.error], false);
    } catch (failure) {
      console.warn("Moving analyst inputs failed", failure);
      const status = failure instanceof RequestError ? failure.status : undefined;
      if (status === 401 || status === 403) {
        onMoved(SIGN_IN, false);
        return;
      }
      // Confirmed JSON 4xx replies (other than 408) are application refusals; 408, non-JSON,
      // network failures and 5xx leave the outcome unknown, so the list is reloaded.
      // A 404 is the one refusal that also reloads: the run left the library or the source was
      // already emptied, so the list drawn is stale.
      const confirmedJson = failure instanceof IqRequestError && failure.hasJsonError;
      const refused =
        confirmedJson && status !== undefined && status >= 400 && status < 500 && status !== 408;
      onMoved(refused ? MOVE_REFUSED : MOVE_UNCONFIRMED, !refused || status === 404);
    } finally {
      setPending(false);
    }
  }

  return (
    <tr className="align-top">
      <th scope="row" className="py-3 pr-3 text-left font-mono text-small font-medium">
        {topic.key}
      </th>
      <td className="px-3 py-3">
        {topic.inputs.length === 0 ? (
          <span className="text-small text-text-small-strong">No inputs</span>
        ) : (
          <ul className="grid gap-3">
            {topic.inputs.map((input) => (
              <InputLine key={input.id} input={input} />
            ))}
          </ul>
        )}
      </td>
      <td className="px-3 py-3">
        <select
          className={FIELD}
          aria-label={`Issuer for ${topic.key}`}
          aria-describedby={stateId}
          value={run}
          onChange={(event) => {
            setRun(event.target.value);
          }}
        >
          <option value="">Choose an issuer</option>
          {issuers.map((issuer) => (
            <option key={issuer.run} value={issuer.run}>
              {`${issuer.name} (${issuer.key})`}
            </option>
          ))}
        </select>
        <p id={stateId} className="mt-1 min-h-5 text-small text-text-small-strong">
          {pickerState(target)}
        </p>
      </td>
      <td className="px-3 py-3">
        <input
          className={FIELD}
          type="text"
          aria-label={`Reason for ${topic.key}`}
          aria-required="true"
          maxLength={500}
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
          }}
        />
        {reasonState === "character" && (
          <p className="mt-1 text-small text-error-text">{badCharacterSentence("reason")}</p>
        )}
      </td>
      <td className="py-3 pl-3">
        <Button
          type="button"
          size="sm"
          aria-label={`Move ${topic.key}`}
          isDisabled={needed || pending}
          onPress={() => void move()}
        >
          Move
        </Button>
      </td>
    </tr>
  );
}

function TopicTable({
  reply,
  generation,
  onMoved,
}: {
  reply: UnmatchedReply;
  generation: number;
  onMoved: (failure: string | null, reload: boolean) => void;
}) {
  if (reply.topics.length === 0)
    return <p className="text-body">No analyst input is waiting to be matched</p>;
  return (
    <div className="overflow-x-auto">
      <table
        aria-labelledby="unmatched-inputs-title"
        className="w-full border-collapse text-left text-small"
      >
        <thead>
          <tr className="border-b border-[var(--cs-border)] text-caption text-text-small-strong">
            <th className="py-2 pr-3 font-medium">Topic</th>
            <th className="px-3 py-2 font-medium">Inputs</th>
            <th className="px-3 py-2 font-medium">Issuer</th>
            <th className="px-3 py-2 font-medium">Reason</th>
            <th className="py-2 pl-3 font-medium">
              <span className="sr-only">Action</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--cs-border)]">
          {reply.topics.map((topic) => (
            <MoveRow
              key={`${String(generation)}:${String(topic.id)}`}
              topic={topic}
              issuers={reply.issuers}
              onMoved={onMoved}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <section aria-labelledby="unmatched-inputs-title" className="cs-ops-card my-4">
      <h2 id="unmatched-inputs-title" className="mb-3 text-h4 font-semibold text-[var(--cs-ink)]">
        Unmatched analyst inputs
      </h2>
      {children}
    </section>
  );
}

type Loaded =
  | { state: "loading" }
  | { state: "list"; reply: UnmatchedReply }
  | { state: "off"; reason: string | undefined }
  | { state: "failed" };

function useUnmatched(enabled: boolean) {
  const [loaded, setLoaded] = useState<Loaded>({ state: "loading" });
  const [generation, setGeneration] = useState(0);
  const reload = useCallback(() => {
    // The old list leaves the page at once, so no pick or reason made against it is usable
    // or kept once the new list arrives.
    setLoaded({ state: "loading" });
    setGeneration((count) => count + 1);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    getUnmatched(controller.signal).then(
      (reply) => {
        if (controller.signal.aborted) return;
        if (!isFailure(reply)) setLoaded({ state: "list", reply });
        else if (reply.error === "iq_unavailable")
          setLoaded({ state: "off", reason: reply.reason });
        else {
          console.warn("The unmatched analyst inputs could not be read", reply.error);
          setLoaded({ state: "failed" });
        }
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        // With analyst inputs off, a 404 is a service with no account store: it draws nothing
        // and is not logged. Any other failure is logged and, with inputs on, drawn as failed.
        const absent = failure instanceof RequestError && failure.status === 404;
        if (enabled || !absent)
          console.warn("The unmatched analyst inputs could not be read", failure);
        setLoaded({ state: "failed" });
      },
    );
    return () => {
      controller.abort();
    };
  }, [enabled, generation]);
  return { loaded, generation, reload };
}

function Unmatched({ enabled }: { enabled: boolean }) {
  const { loaded, generation, reload } = useUnmatched(enabled);
  const [notice, setNotice] = useState<string | null>(null);
  const onMoved = useCallback(
    (failure: string | null, again: boolean) => {
      setNotice(failure);
      if (again) reload();
    },
    [reload],
  );
  if (loaded.state === "off")
    return <Frame>{<p className="text-body">{offSentence(loaded.reason)}</p>}</Frame>;
  // With analyst inputs off, only the off sentence is drawn: any other reply draws nothing.
  if (!enabled) return null;
  if (loaded.state === "loading")
    return (
      <Frame>
        {notice !== null && (
          <p role="alert" className="mb-3 text-small text-error-text">
            {notice}
          </p>
        )}
        <Skeleton lines={3} />
      </Frame>
    );
  if (loaded.state === "failed")
    return (
      <Frame>
        {notice !== null && (
          <p role="alert" className="mb-3 text-small text-error-text">
            {notice}
          </p>
        )}
        <p role="alert" className="mb-3 text-small text-error-text">
          The unmatched analyst inputs could not be loaded
        </p>
        <Button type="button" size="sm" onPress={reload}>
          Retry
        </Button>
      </Frame>
    );
  return (
    <Frame>
      {notice !== null && (
        <p role="alert" className="mb-3 text-small text-error-text">
          {notice}
        </p>
      )}
      <TopicTable reply={loaded.reply} generation={generation} onMoved={onMoved} />
    </Frame>
  );
}

/**
 * The Admin page's list of topics that wait for an issuer (IQ slice 0, Task 8). Drawn for an
 * Admin only; with analyst inputs off it asks the list once, for the reason it is off.
 */
export function UnmatchedInputs() {
  const { value: account, error } = useResource(readAccount);
  const enabled = useIqInputs();
  useEffect(() => {
    if (error) console.error("The signed-in account could not be read:", error);
  }, [error]);
  if (account?.profile_type !== "admin" || enabled === undefined) return null;
  return <Unmatched enabled={enabled} />;
}
