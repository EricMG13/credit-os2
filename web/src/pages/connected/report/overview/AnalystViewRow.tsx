import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { readAccount } from "../../account";
import {
  FIGURES_NOT_CHECKED,
  getInputs,
  postInput,
  useIqInputs,
  withdrawInput,
  type InputsReply,
  type PublishedInput,
  type WithdrawnInput,
} from "../../iq/api";
import { asOfDate } from "../../runFigures";
import { useResource } from "../../useResource";
import { settle, STALE_WRITE, type Outcome } from "./analystView";
import { NoteDialog, WithdrawDialog } from "./AnalystViewDialogs";
import { Tile } from "./Tile";

type Target = {
  id: number | `r${number}`;
  rev: number;
  title: string;
  optionalReason: boolean;
};
type Open = { kind: "note" } | { kind: "withdraw"; target: Target };

const day = (at: string) => asOfDate(at.slice(0, 10));

function runLine(note: PublishedInput) {
  if (!note.runAvailable) {
    return note.runAsOf === null
      ? "run no longer available"
      : `run no longer available (${asOfDate(note.runAsOf)})`;
  }
  return note.runAsOf === null ? null : `written on the run of ${asOfDate(note.runAsOf)}`;
}

function Withdraw({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Button color="link-gray" size="sm" aria-label={label} onPress={onPress}>
      Withdraw
    </Button>
  );
}

function Note({ note, withdraw }: { note: PublishedInput; withdraw: WithdrawControl }) {
  const run = runLine(note);
  return (
    <li
      className={cx(
        "flex min-w-0 flex-col gap-1 border-t border-border-subtle pt-3",
        "first:border-t-0 first:pt-0",
      )}
    >
      {note.text === null ? null : (
        <p className="text-small text-pretty break-words whitespace-pre-wrap text-text-primary">
          {note.text}
        </p>
      )}
      <div
        className={cx(
          "flex flex-wrap items-center gap-x-3 gap-y-1",
          "text-caption text-text-small-strong",
        )}
      >
        <span className="font-medium">{note.author.name}</span>
        <span>{day(note.committedAt)}</span>
        {run === null ? null : <span>{run}</span>}
        {note.figuresUnchecked ? <span>{FIGURES_NOT_CHECKED}</span> : null}
        {withdraw(note.id, note.rev, "note", note.author.name, note.mine, false)}
      </div>
    </li>
  );
}

function WithdrawnLine({ item }: { item: WithdrawnInput }) {
  return (
    <li className="flex flex-col gap-0.5 text-caption text-text-small-strong">
      <p>
        {`${item.author.name}, ${day(item.committedAt)}. `}
        {`Withdrawn by ${item.withdrawnBy.name} on ${day(item.withdrawnAt)}.`}
      </p>
      {item.reason === null ? null : (
        <p>
          <span>Reason: </span>
          <span>{item.reason}</span>
        </p>
      )}
    </li>
  );
}

type WithdrawControl = (
  id: Target["id"],
  rev: number,
  noun: "note" | "review",
  name: string,
  mine: boolean,
  optional: boolean,
) => ReactNode;

function compareInputsDesc(a: PublishedInput, b: PublishedInput): number {
  if (a.committedAt !== b.committedAt) {
    return a.committedAt < b.committedAt ? 1 : -1;
  }
  if (typeof a.id === "number" && typeof b.id === "number") {
    return b.id - a.id;
  }
  // reply.notes only contains integer InputRow.id values (`react_frontend/iq.py:290-292`).
  const aId = String(a.id);
  const bId = String(b.id);
  return aId === bId ? 0 : aId < bId ? 1 : -1;
}

function Content({ reply, withdraw }: { reply: InputsReply; withdraw: WithdrawControl }) {
  const notes = [...reply.notes].sort(compareInputsDesc);
  if (notes.length + reply.reviewed.length + reply.withdrawn.length === 0) {
    return <p className="text-small text-text-secondary">No analyst has commented yet</p>;
  }
  return (
    <div className="flex flex-col gap-4">
      {notes.length === 0 ? null : (
        <ul className="flex flex-col gap-3">
          {notes.map((note) => (
            <Note key={note.id} note={note} withdraw={withdraw} />
          ))}
        </ul>
      )}
      {reply.reviewed.length === 0 ? null : (
        <ul className="flex flex-col gap-1">
          {reply.reviewed.map((mark) => (
            <li key={mark.id} className="flex items-center gap-3 text-small text-text-primary">
              <span>{`${mark.author.name} reviewed this run on ${day(mark.committedAt)}`}</span>
              {withdraw(mark.id, mark.rev, "review", mark.author.name, mark.mine, true)}
            </li>
          ))}
        </ul>
      )}
      {reply.withdrawn.length === 0 ? null : (
        <ul className="flex flex-col gap-2">
          {reply.withdrawn.map((item) => (
            <WithdrawnLine key={item.id} item={item} />
          ))}
        </ul>
      )}
    </div>
  );
}

function Block({ folder }: { folder: string }) {
  const load = useCallback((signal: AbortSignal) => getInputs(folder, signal), [folder]);
  const inputs = useResource(load, { keepPreviousValue: true });
  const account = useResource(readAccount);
  const [notice, setNotice] = useState<string | null>(null);
  const [open, setOpen] = useState<Open | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const reviewingRef = useRef(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  useEffect(() => {
    if (inputs.error) console.error("Analyst views could not be loaded:", inputs.error);
  }, [inputs.error]);
  useEffect(() => {
    if (account.error) console.error("The signed-in account could not be read:", account.error);
  }, [account.error]);

  const admin = account.value?.profile_type === "admin";
  const done = (outcome: Outcome) => {
    setOpen(null);
    setNotice(outcome.kind === "stale" ? STALE_WRITE : null);
    inputs.retry();
  };
  const review = () => {
    if (reviewing || reviewingRef.current) return;
    reviewingRef.current = true;
    setReviewing(true);
    setNotice(null);
    void settle(() => postInput({ kind: "reviewed", run: folder })).then((outcome) => {
      reviewingRef.current = false;
      if (!mountedRef.current) return;
      setReviewing(false);
      if (outcome.kind === "refused") setNotice(outcome.text);
      else done(outcome);
    });
  };
  const withdraw: WithdrawControl = (id, rev, noun, name, mine, optional) =>
    mine || admin ? (
      <Withdraw
        label={`Withdraw ${noun} by ${name}`}
        onPress={() => {
          setOpen({
            kind: "withdraw",
            target: {
              id,
              rev,
              title: `Withdraw ${noun}`,
              optionalReason: optional && mine,
            },
          });
        }}
      />
    ) : null;
  const sendWithdraw = (target: Target, reason: string) => {
    const body = reason === "" ? { rev: target.rev } : { rev: target.rev, reason };
    return typeof target.id === "number"
      ? withdrawInput(target.id, body)
      : withdrawInput(target.id, { ...body, run: folder });
  };

  const reply = inputs.error ? undefined : inputs.value;
  return (
    <Tile span={12} head="small" label="Analyst view" title="Analyst view">
      {inputs.error ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-small text-text-primary">Analyst views could not be loaded</p>
          <Button color="secondary" size="sm" onPress={inputs.retry}>
            Retry
          </Button>
        </div>
      ) : reply === undefined ? (
        <p className="text-small text-text-secondary">Loading analyst views</p>
      ) : (
        <>
          <Content reply={reply} withdraw={withdraw} />
          {reply.canWrite || reply.canNote ? (
            <div className="flex flex-wrap gap-3">
              {reply.canWrite ? (
                <Button
                  color="secondary"
                  size="sm"
                  isDisabled={reviewing}
                  aria-pressed={reply.reviewed.some((mark) => mark.mine)}
                  onPress={review}
                >
                  Reviewed
                </Button>
              ) : null}
              {reply.canNote ? (
                <Button
                  color="secondary"
                  size="sm"
                  onPress={() => {
                    setOpen({ kind: "note" });
                  }}
                >
                  Add note
                </Button>
              ) : null}
            </div>
          ) : null}
        </>
      )}
      {notice === null ? null : (
        <p role="status" className="text-small text-text-primary">
          {notice}
        </p>
      )}
      {open?.kind === "note" ? (
        <NoteDialog
          folder={folder}
          send={(text) => postInput({ kind: "note", run: folder, text, publicConfirmed: true })}
          onDone={done}
          onClose={() => {
            setOpen(null);
          }}
        />
      ) : null}
      {open?.kind === "withdraw" ? (
        <WithdrawDialog
          key={String(open.target.id)}
          title={open.target.title}
          reasonOptional={open.target.optionalReason}
          send={(reason) => sendWithdraw(open.target, reason)}
          onDone={done}
          onClose={() => {
            setOpen(null);
          }}
        />
      ) : null}
    </Tile>
  );
}

/** The Overview's "Analyst view" tile; not drawn while analyst inputs are not known to be on. */
export function AnalystViewRow({ folder }: { folder: string }) {
  return useIqInputs() === true ? <Block key={folder} folder={folder} /> : null;
}
