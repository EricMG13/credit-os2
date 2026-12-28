import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Alert } from "@/components/alert/Alert";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { TextArea } from "../../../signal/parts/TextArea";
import { badCharacterSentence, checkText, settle, type Outcome } from "./analystView";

const NOTE_LIMIT = 2000;
const REASON_LIMIT = 500;

/** One modal write: the dialog stays open, with what was typed, while the service refuses. */
function WriteDialog({
  title,
  action,
  valid,
  problem = null,
  send,
  onDone,
  onClose,
  children,
}: {
  title: string;
  action: string;
  valid: boolean;
  problem?: string | null;
  send: () => Promise<object>;
  onDone: (outcome: Outcome) => void;
  onClose: () => void;
  children: ReactNode;
}) {
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const busyRef = useRef(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  const submit = () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setRefusal(null);
    void settle(send).then((outcome) => {
      busyRef.current = false;
      if (!mountedRef.current) return;
      setBusy(false);
      if (outcome.kind === "refused") setRefusal(outcome.text);
      else onDone(outcome);
    });
  };
  return (
    <ModalOverlay
      isOpen
      isDismissable={!busy}
      isKeyboardDismissDisabled={busy}
      onOpenChange={(open) => {
        if (!open && !busy && !busyRef.current) onClose();
      }}
    >
      <Modal className="sm:max-w-160">
        <Dialog aria-labelledby={titleId}>
          <form
            noValidate
            className="flex flex-col gap-5 p-5 sm:p-6"
            onSubmit={(event) => {
              event.preventDefault();
              if (valid && !busy && !busyRef.current) submit();
            }}
          >
            <h2 id={titleId} className="font-display text-h3 text-text-primary">
              {title}
            </h2>
            {children}
            {problem === null ? null : <Alert tone="error" title={problem} />}
            {refusal === null ? null : <Alert tone="error" title={refusal} />}
            <div className="flex flex-wrap justify-end gap-3">
              <Button color="secondary" isDisabled={busy} onPress={onClose}>
                Cancel
              </Button>
              <Button type="submit" isDisabled={!valid || busy}>
                {action}
              </Button>
            </div>
          </form>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

export function NoteDialog({
  folder,
  send,
  onDone,
  onClose,
}: {
  folder: string;
  send: (text: string) => Promise<object>;
  onDone: (outcome: Outcome) => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    box.current?.focus();
  }, []);
  const [confirmed, setConfirmed] = useState(false);
  const state = checkText(text, NOTE_LIMIT);
  const valid = state === "ok" && confirmed;
  return (
    <WriteDialog
      title="Add note"
      action="Save"
      valid={valid}
      problem={
        state === "character"
          ? badCharacterSentence("note")
          : state === "length"
            ? "A note is at most 2,000 characters."
            : null
      }
      send={() => send(text.trim())}
      onDone={onDone}
      onClose={onClose}
    >
      <TextArea
        label="Note"
        textAreaRef={box}
        hint="Plain text, 1 to 2,000 characters."
        rows={5}
        value={text}
        onChange={setText}
        name={`note-${folder}`}
      />
      <label className="flex min-h-8 cursor-pointer items-center gap-2 text-small text-text-primary">
        <input
          type="checkbox"
          className="size-4 shrink-0 accent-action"
          checked={confirmed}
          onChange={(event) => {
            setConfirmed(event.target.checked);
          }}
        />
        This note holds only public information
      </label>
    </WriteDialog>
  );
}

export function WithdrawDialog({
  title,
  reasonOptional,
  send,
  onDone,
  onClose,
}: {
  title: string;
  reasonOptional: boolean;
  send: (reason: string) => Promise<object>;
  onDone: (outcome: Outcome) => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    box.current?.focus();
  }, []);
  const trimmed = reason.trim();
  const state = checkText(reason, REASON_LIMIT);
  return (
    <WriteDialog
      title={title}
      action="Withdraw"
      valid={state === "ok" || (reasonOptional && state === "empty")}
      problem={
        state === "character"
          ? badCharacterSentence("reason")
          : state === "length"
            ? "A reason is at most 500 characters."
            : null
      }
      send={() => send(trimmed)}
      onDone={onDone}
      onClose={onClose}
    >
      <Input
        label="Reason"
        ref={box}
        hint={reasonOptional ? "Optional." : "A reason is needed."}
        value={reason}
        onChange={setReason}
      />
    </WriteDialog>
  );
}
