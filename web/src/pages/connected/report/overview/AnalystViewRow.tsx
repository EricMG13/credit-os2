import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { StatusShape } from "@/components/status/shapes";
import { cx } from "@/utils/cx";
import { hasIqAccess, readAccount } from "../../account";
import {
  FIGURES_NOT_CHECKED,
  getInputs,
  postInput,
  useIqInputs,
  withdrawInput,
  type Comparison,
  type InputsReply,
  type LeadingBlock,
  type PublishedInput,
  type WithdrawnInput,
} from "../../iq/api";
import { asOfDate } from "../../runFigures";
import { useResource } from "../../useResource";
import { settle, STALE_WRITE, type Outcome } from "./analystView";
import { NoteDialog, WithdrawDialog } from "./AnalystViewDialogs";
import { analystRunLine, DeskViewHero } from "./DeskViewHero";
import { Tile } from "./Tile";

type Target = {
  id: number | `r${number}`;
  rev: number;
  title: string;
  optionalReason: boolean;
};
type Open = { kind: "note" } | { kind: "withdraw"; target: Target };

const day = (at: string) => asOfDate(at.slice(0, 10));

function Withdraw({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Button
      color="link-gray"
      size="sm"
      className="min-h-8 min-w-8"
      aria-label={label}
      onPress={onPress}
    >
      Withdraw
    </Button>
  );
}

function Note({ note, withdraw }: { note: PublishedInput; withdraw: WithdrawControl }) {
  const run = analystRunLine(note);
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
    <li className="flex flex-col gap-1 text-caption font-normal text-text-small-strong">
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

function ComparisonLine({ comparison }: { comparison: Comparison }) {
  if (comparison.kind === "none") {
    return <p className="text-small text-text-small-strong">{comparison.text}</p>;
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-small text-text-primary">
      {comparison.kind === "differs" ? (
        <span className="inline-flex shrink-0 text-pastel-amber-ink">
          <StatusShape shape="triangle" />
        </span>
      ) : null}
      <span>{comparison.text}</span>
      <Badge size="sm" color="gray" className="bg-surface-card text-text-small-strong">
        computed
      </Badge>
    </div>
  );
}

function LeadingSection({
  leading,
  researchIssuer,
  researchIssuerKey,
}: {
  leading: LeadingBlock;
  researchIssuer?: string;
  researchIssuerKey?: string;
}) {
  const { leader, comparison, followers, withdrawn } = leading;
  const divider = "border-t border-border-subtle pt-3";
  const metaRow =
    "flex flex-wrap items-center gap-x-3 gap-y-1 text-caption font-normal text-text-small-strong";
  return (
    <div className="flex flex-col gap-3">
      <DeskViewHero
        leading={leading}
        as="h4"
        researchIssuer={researchIssuer}
        researchIssuerKey={researchIssuerKey}
      >
        {comparison === null ? null : <ComparisonLine comparison={comparison} />}
      </DeskViewHero>
      {followers.length === 0 ? null : (
        <ul className={cx("flex flex-col gap-2", leader !== null && divider)}>
          {followers.map((item) => {
            const run = analystRunLine(item);
            return (
              <li key={item.id} className={metaRow}>
                <span className="font-medium text-text-primary">{item.label}</span>
                <span>{day(item.committedAt)}</span>
                {run === null ? null : <span>{run}</span>}
              </li>
            );
          })}
        </ul>
      )}
      {withdrawn.length === 0 ? null : (
        <ul
          className={cx(
            "flex flex-col gap-2",
            (leader !== null || followers.length > 0) && divider,
          )}
        >
          {withdrawn.map((item) => (
            <WithdrawnLine key={item.id} item={item} />
          ))}
        </ul>
      )}
    </div>
  );
}

function Content({
  reply,
  withdraw,
  researchIssuer,
  researchIssuerKey,
}: {
  reply: InputsReply;
  withdraw: WithdrawControl;
  researchIssuer?: string;
  researchIssuerKey?: string;
}) {
  const notes = [...reply.notes].sort(compareInputsDesc);
  const l = reply.leading;
  const leading =
    l && (l.leader !== null || l.followers.length > 0 || l.withdrawn.length > 0) ? l : null;
  if (!leading && notes.length + reply.reviewed.length + reply.withdrawn.length === 0) {
    return <p className="text-small text-text-small-strong">No analyst has commented yet</p>;
  }
  return (
    <div className="flex flex-col gap-4">
      {leading === null ? null : (
        <LeadingSection
          leading={leading}
          researchIssuer={researchIssuer}
          researchIssuerKey={researchIssuerKey}
        />
      )}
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

type AnalystViewRowProps = {
  folder: string;
  issuer?: string;
  issuerKey?: string;
  renderCall?: (hasDeskView: boolean) => ReactNode;
};

const skipAccount = () => Promise.resolve(null);

function Block({ folder, issuer, issuerKey, renderCall }: AnalystViewRowProps) {
  const enabled = useIqInputs() === true;
  const load = useCallback(
    (signal: AbortSignal) => (enabled ? getInputs(folder, signal) : Promise.resolve(undefined)),
    [enabled, folder],
  );
  const inputs = useResource(load, { keepPreviousValue: true });
  const account = useResource(enabled ? readAccount : skipAccount);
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

  const viewer = account.value;
  const admin = viewer?.profile_type === "admin";
  const reply = inputs.error ? undefined : inputs.value;
  const hasDeskView = enabled && inputs.value?.leading?.leader != null;
  const call = useMemo(() => renderCall?.(hasDeskView), [hasDeskView, renderCall]);
  const refresh = (outcome: Outcome) => {
    setNotice(outcome.kind === "stale" ? STALE_WRITE : null);
    inputs.retry();
  };
  const done = (outcome: Outcome) => {
    setOpen(null);
    refresh(outcome);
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
      else refresh(outcome);
    });
  };
  const withdraw: WithdrawControl = (id, rev, noun, name, mine, optional) =>
    (reply?.canWrite && mine) || admin ? (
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

  const canOpenNotes =
    (reply?.canWrite || reply?.canNote) &&
    viewer != null &&
    viewer.profile_type !== "reader" &&
    hasIqAccess(viewer, viewer.local ? "off" : admin ? "admin" : "other");
  const reviewedByMe = reply !== undefined && reply.reviewed.some((mark) => mark.mine);
  const analystTile = enabled ? (
    <Tile key="analyst" span={12} head="small" label="Analyst view" title="Analyst view">
      {inputs.error ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-small text-text-primary">Analyst views could not be loaded</p>
          <Button color="secondary" size="sm" onPress={inputs.retry}>
            Retry
          </Button>
        </div>
      ) : reply === undefined ? (
        <p className="text-small text-text-small-strong">Loading analyst views</p>
      ) : (
        <>
          <Content
            reply={reply}
            withdraw={withdraw}
            researchIssuer={canOpenNotes ? issuer : undefined}
            researchIssuerKey={canOpenNotes ? issuerKey : undefined}
          />
          {reply.canWrite || reply.canNote ? (
            <div className="flex flex-wrap gap-3">
              {reply.canWrite ? (
                <Button
                  color={reviewedByMe ? "action-subtle" : "secondary"}
                  size="sm"
                  isDisabled={reviewing}
                  aria-pressed={reviewedByMe}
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
  ) : null;
  // The model call stays mounted while the analyst tile moves into reading order.
  return (
    <>
      {hasDeskView ? analystTile : null}
      {call}
      {hasDeskView ? null : analystTile}
    </>
  );
}

/** The Overview's "Analyst view" tile; not drawn while analyst inputs are not known to be on. */
export function AnalystViewRow(props: AnalystViewRowProps) {
  return <Block key={props.folder} {...props} />;
}
