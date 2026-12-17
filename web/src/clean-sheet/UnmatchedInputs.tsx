import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { readAccount } from "../pages/connected/account";
import { RequestError } from "../pages/connected/api";
import {
  assignTopic,
  getUnmatched,
  useIqInputs,
  type AssignBody,
  type Refusal,
  type UnmatchedReply,
} from "../pages/connected/iq/api";
import { errorText, useResource } from "../pages/connected/useResource";
import { CleanErrorState } from "./Limitations";

type Topic = UnmatchedReply["topics"][number];
type Issuer = UnmatchedReply["issuers"][number];
type Load = { status: "loading" } | { status: "failed"; text: string } | UnmatchedReplyLoaded;
type UnmatchedReplyLoaded = { status: "ready"; reply: UnmatchedReply };

const CONFLICT = "This changed elsewhere and has been reloaded";
const OFF = "Analyst inputs are off";
const REFUSALS: Record<Refusal["error"], string> = {
  library_unavailable: "The library cannot be read right now. Nothing was saved",
  private_case: "A note cannot be added to a private case. Nothing was saved",
  source_matched: "This topic already belongs to a current issuer. Nothing was moved",
  iq_unavailable: "Analyst inputs are switched off on this service. Nothing was saved",
};
const OFF_REASONS: Record<string, string> = {
  not_this_build: "The analyst inputs store was not made by this build. Analyst inputs are off",
  unknown_version:
    "The analyst inputs store has a version this build does not know. Analyst inputs are off",
  not_private: "The analyst inputs folder or file is open to other users. Analyst inputs are off",
  cannot_open: "The analyst inputs store could not be opened. Analyst inputs are off",
};
const CONTROL = [
  "min-h-8 w-full rounded-ds-sm border border-border-control bg-surface-card px-2.5 py-1.5",
  "text-small text-text-primary focus-visible:outline-2 focus-visible:outline-focus",
].join(" ");
const HEAD_ROW = "border-b border-[var(--cs-border)] text-caption text-text-small-strong";

const day = (stamp: string) => stamp.slice(0, 10);

function offSentence(reason: unknown) {
  return typeof reason === "string" && Object.hasOwn(OFF_REASONS, reason)
    ? OFF_REASONS[reason]
    : OFF;
}

function assignBody(topic: Topic, issuer: Issuer, reason: string): AssignBody {
  const target = { run: issuer.run, reason, sourceRev: topic.rev, targetKey: issuer.key };
  return issuer.topic
    ? { ...target, targetTopicId: issuer.topic.id, targetRev: issuer.topic.rev }
    : { ...target, targetTopicId: null, targetRev: null };
}

function pickedState(issuer: Issuer | undefined) {
  if (!issuer) return "";
  return issuer.topic && issuer.topic.inputs > 0
    ? `has analyst views (${String(issuer.topic.inputs)})`
    : "no analyst view yet";
}

function InputLine({ input }: { input: Topic["inputs"][number] }) {
  if (input.state === "withdrawn") {
    return (
      <li className="text-small text-text-small-strong">
        {input.author.name}, {day(input.committedAt)}: withdrawn by {input.withdrawnBy.name},{" "}
        {day(input.withdrawnAt)}.{input.reason ? ` ${input.reason}` : ""}
      </li>
    );
  }
  return (
    <li className="text-small text-text-primary">
      <span className="text-text-small-strong">
        {input.author.name}, {day(input.committedAt)}
      </span>
      {input.text !== null && <p className="wrap-anywhere">{input.text}</p>}
      {input.figuresUnchecked && (
        <span className="text-caption text-text-small-strong">figures not checked</span>
      )}
    </li>
  );
}

function TopicRow({
  topic,
  issuers,
  notify,
  reload,
}: {
  topic: Topic;
  issuers: Issuer[];
  notify: (text: string) => void;
  reload: () => void;
}) {
  const [pickedKey, setPickedKey] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const issuer = issuers.find((item) => item.key === pickedKey);
  const trimmed = reason.trim();

  async function submit() {
    if (!issuer || !trimmed || busy) return;
    setBusy(true);
    try {
      const result = await assignTopic(topic.id, assignBody(topic, issuer, trimmed));
      if (!("error" in result)) {
        notify("");
        reload();
      } else if (result.error === "revision_conflict") {
        notify(CONFLICT);
        reload();
      } else {
        notify(REFUSALS[result.error]);
      }
    } catch (failure) {
      console.error("Could not move the analyst inputs", failure);
      notify(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr className="align-top">
      <th scope="row" className="py-2.5 pr-3 text-left font-medium text-text-primary">
        {topic.key}
      </th>
      <td className="px-3 py-2.5">
        <ul className="flex flex-col gap-2">
          {topic.inputs.map((input) => (
            <InputLine key={input.id} input={input} />
          ))}
        </ul>
      </td>
      <td className="px-3 py-2.5">
        <select
          aria-label={`Issuer for ${topic.key}`}
          className={CONTROL}
          value={issuer ? issuer.key : ""}
          onChange={(event) => {
            setPickedKey(event.target.value);
          }}
        >
          <option value="">Choose an issuer</option>
          {issuers.map((item) => (
            <option key={item.key} value={item.key}>
              {item.name} ({item.key})
            </option>
          ))}
        </select>
        <p aria-live="polite" className="mt-1 text-caption text-text-small-strong">
          {pickedState(issuer)}
        </p>
      </td>
      <td className="px-3 py-2.5">
        <input
          aria-label={`Reason for ${topic.key}`}
          className={CONTROL}
          type="text"
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
          }}
        />
      </td>
      <td className="py-2.5 pl-3">
        <Button
          size="sm"
          aria-label={`Move ${topic.key}`}
          isDisabled={!issuer || !trimmed || busy}
          onPress={() => void submit()}
        >
          Move
        </Button>
      </td>
    </tr>
  );
}

function useUnmatched() {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getUnmatched(controller.signal).then(
      (reply) => {
        if (controller.signal.aborted) return;
        if ("error" in reply) {
          console.error("The unmatched analyst inputs were refused", reply.error);
          setLoad({ status: "failed", text: errorText(null) });
          return;
        }
        setLoad({ status: "ready", reply });
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        console.error("Could not load the unmatched analyst inputs", failure);
        setLoad({ status: "failed", text: errorText(failure) });
      },
    );
    return () => {
      controller.abort();
    };
  }, [attempt]);
  const reload = useCallback(() => {
    setAttempt((count) => count + 1);
  }, []);
  return { load, reload };
}

function UnmatchedList() {
  const { load, reload } = useUnmatched();
  const [notice, setNotice] = useState("");
  if (load.status === "loading") return null;
  if (load.status === "failed") return <CleanErrorState title={load.text} onRetry={reload} />;
  const { topics, issuers } = load.reply;
  return (
    <>
      {notice && <p role="status">{notice}</p>}
      {topics.length === 0 ? (
        <p className="text-small text-text-small-strong">
          No analyst input is waiting to be matched
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table aria-labelledby="unmatched-title" className="w-full border-collapse text-left">
            <thead>
              <tr className={HEAD_ROW}>
                <th className="py-2 pr-3 font-medium">Key</th>
                <th className="px-3 py-2 font-medium">Inputs</th>
                <th className="px-3 py-2 font-medium">Issuer</th>
                <th className="px-3 py-2 font-medium">Reason</th>
                <th className="py-2 pl-3 font-medium">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--cs-border)]">
              {topics.map((topic) => (
                <TopicRow
                  key={topic.id}
                  topic={topic}
                  issuers={issuers}
                  notify={setNotice}
                  reload={reload}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function OffNotice() {
  const [text, setText] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    getUnmatched(controller.signal).then(
      (reply) => {
        if (controller.signal.aborted) return;
        if ("error" in reply && reply.error === "iq_unavailable") {
          setText(offSentence(reply.reason));
        }
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        // A service with no account store has no route: the 404 draws nothing.
        if (failure instanceof RequestError && failure.status === 404) return;
        console.error("Could not ask whether analyst inputs are off", failure);
      },
    );
    return () => {
      controller.abort();
    };
  }, []);
  if (!text) return null;
  return (
    <Section>
      <p role="status">{text}</p>
    </Section>
  );
}

function Section({ children }: { children: ReactNode }) {
  return (
    <section aria-labelledby="unmatched-title" className="cs-ops-card">
      <h2 id="unmatched-title" className="mb-3 text-h4 font-semibold text-text-primary">
        Analyst inputs waiting for an issuer
      </h2>
      {children}
    </section>
  );
}

function UnmatchedPanel() {
  const iqInputs = useIqInputs();
  if (iqInputs === undefined) return null;
  return iqInputs ? (
    <Section>
      <UnmatchedList />
    </Section>
  ) : (
    <OffNotice />
  );
}

/** The Admin list of analyst-input topics that wait for an issuer, and the move onto one. */
export function UnmatchedInputs() {
  const { value: account } = useResource(readAccount);
  return account?.profile_type === "admin" ? <UnmatchedPanel /> : null;
}
