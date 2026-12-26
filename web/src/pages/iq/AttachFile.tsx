import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { attachFile } from "./api";
import type { TranscriptFailure as Failure, SessionReply } from "./api";
import { isFailure, LABEL_WOULD_RISE_NOTICE } from "./refusals";
import type { AttachPopoverProps } from "./workbenchTypes";

type AttachedFile = SessionReply["files"][number];
type FileMark = "public" | "private";
type Target = { id: string; rev: number };
type Pending = { file: File; mark: FileMark; target: Target; replaces?: number };
type PopoverUpload = AttachPopoverProps & {
  popover: true;
  onClose: (restoreFocus?: boolean) => void;
  onNavigate?: (path: string) => void;
};
const MARKS = ["public", "private"] as const;

function UploadForm(p: {
  busy: boolean;
  replaceId?: number;
  droppedFile?: File | null;
  uploading?: boolean;
  onSubmit: (file: File, mark: FileMark) => void;
  onCancel?: () => void;
}) {
  const [file, setFile] = useState<File | null>(p.droppedFile ?? null);
  const [mark, setMark] = useState<FileMark | "">("");
  const inputId = useId();
  const radioName = `${inputId}-mark`;
  return (
    <form
      className="flex flex-wrap items-center gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (file && mark && !p.busy) p.onSubmit(file, mark);
      }}
    >
      <label htmlFor={inputId} className="text-small font-medium text-text-small-strong">
        {p.replaceId === undefined ? "Attach file" : "Replacement file"}
      </label>
      <input
        id={inputId}
        type="file"
        disabled={p.busy}
        className="min-h-8 max-w-full text-small text-[var(--cs-ink)] file:mr-2 file:min-h-8
          file:rounded-[var(--cs-radius-control)] file:border file:border-[var(--cs-border-control)]
          file:bg-[var(--cs-surface)] file:px-3 file:text-small file:font-medium
          file:text-[var(--cs-ink)] disabled:file:bg-[var(--cs-surface-muted)]
          disabled:file:text-text-disabled"
        onChange={(e) => {
          setMark("");
          setFile(e.target.files?.[0] ?? null);
        }}
      />
      {file && file === p.droppedFile && (
        <span className="wrap-anywhere text-small">{file.name}</span>
      )}
      <fieldset className="flex items-center gap-4">
        <legend className="sr-only">File mark</legend>
        {MARKS.map((value) => (
          <label key={value} className="flex min-h-8 items-center gap-2 text-small">
            <input
              type="radio"
              name={radioName}
              value={value}
              checked={mark === value}
              disabled={p.busy}
              onChange={() => {
                setMark(value);
              }}
            />
            <span>{value === "public" ? "Public file" : "Private file"}</span>
          </label>
        ))}
      </fieldset>
      <Button
        type="submit"
        size="sm"
        color={p.onCancel ? "primary" : "secondary"}
        isDisabled={p.busy || file === null || mark === ""}
      >
        {p.replaceId === undefined ? "Attach" : "Confirm replace"}
      </Button>
      {p.onCancel && (
        <Button size="sm" color="secondary" isDisabled={p.uploading ?? p.busy} onPress={p.onCancel}>
          Cancel
        </Button>
      )}
    </form>
  );
}

export function FileBadges({ file }: { file: AttachedFile }) {
  return (
    <>
      <span className="min-w-0 wrap-anywhere text-small font-medium text-[var(--cs-ink)]">
        {file.name}
      </span>
      <Badge size="sm" color={file.mark === "private" ? "warning" : "gray"}>
        {file.mark === "private" ? "Private" : "Public"}
      </Badge>
      {file.state === "replaced" && (
        <Badge size="sm" color="gray">
          Replaced
        </Badge>
      )}
    </>
  );
}

type AttachFileProps = {
  sessionId: string;
  rev: number;
  files: readonly AttachedFile[];
  disabled?: boolean;
  onUploaded: (result: AttachedFile & { rev: number; replaces?: number }) => void;
  onSessionError?: (failure: Failure) => boolean;
  onNavigate?: (path: string) => void;
};

export function AttachFile(p: AttachFileProps | PopoverUpload) {
  const popover = "popover" in p ? p : null;
  const files = "files" in p ? p.files : [];
  const droppedFile = popover?.droppedFile;
  const [drop, setDrop] = useState({ seen: droppedFile, file: droppedFile });
  const [resetCount, setResetCount] = useState(0);
  const [replacingId, setReplacingId] = useState<number | null>(null);
  const [uploading, setUploading] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const revOverride = useRef<(Target & { base?: number }) | null>(null);
  const epochRef = useRef(0);
  const sectionRef = useRef<HTMLElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const isPopover = popover !== null;
  const { sessionId, rev: baseRev } = p;
  useEffect(() => {
    if (isPopover) headingRef.current?.focus();
    return () => {
      epochRef.current += 1;
    };
  }, [isPopover, sessionId]);
  if (drop.seen !== droppedFile) {
    const acceptDrop = !uploading && !pending;
    setDrop({ seen: droppedFile, file: acceptDrop ? droppedFile : drop.file });
    if (acceptDrop) {
      setResetCount((n) => n + 1);
      setErrorMessage(null);
    }
  }
  const baseId = useId();
  const unavailable = sessionId ? baseRev === undefined : !popover?.onEnsureSession;
  const busy = Boolean(p.disabled) || uploading || unavailable;
  function close() {
    const active = document.activeElement;
    popover?.onClose(active === document.body || sectionRef.current?.contains(active));
  }

  async function runUpload(file: File, mark: FileMark, replaces?: number, target?: Target) {
    const token = epochRef.current;
    let current = target;
    setUploading(true);
    setErrorMessage(null);
    try {
      const saved = revOverride.current;
      if (saved && (!sessionId || (saved.id === sessionId && saved.base === baseRev)))
        current ??= saved;
      current ??=
        sessionId && baseRev !== undefined
          ? { id: sessionId, rev: baseRev }
          : await popover?.onEnsureSession?.();
      if (!current || epochRef.current !== token) return;
      if (!sessionId) revOverride.current = current;
      const { id, rev } = current;
      const reply = await attachFile(id, file, file.name, mark, rev, replaces, Boolean(target));
      if (epochRef.current !== token) return;
      setPending(null);
      if ("onAttached" in p) {
        p.onAttached(id);
        close();
        return;
      }
      if (replaces === undefined) setResetCount((n) => n + 1);
      else setReplacingId(null);
      p.onUploaded({ ...reply, replaces });
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      const failure = isFailure(error) ? error : null;
      if (current && failure?.status === 409 && failure.error === "label_would_rise") {
        setPending({ file, mark, target: current, replaces });
        return;
      }
      const conflict = failure?.status === 409 && failure.error === "revision_conflict";
      const latest = conflict ? failure.current : undefined;
      if (latest?.rev !== undefined && current?.id === latest.id) {
        revOverride.current = { id: latest.id, rev: latest.rev, base: baseRev };
      }
      setPending(null);
      if (failure && "onSessionError" in p && p.onSessionError?.(failure)) return;
      if (!failure) console.warn("IQ file upload failed", error);
      setErrorMessage(failure?.message ?? "Could not attach this file.");
    } finally {
      if (epochRef.current === token) setUploading(false);
    }
  }

  const startSeparate = () => {
    setPending(null);
    if (p.onNavigate) p.onNavigate("/iq");
    else window.history.pushState(null, "", "/iq");
    popover?.onClose(false);
  };
  const confirm = () => {
    if (!pending || busy) return;
    void runUpload(pending.file, pending.mark, pending.replaces, pending.target);
  };
  function onKeyDown(e: KeyboardEvent<HTMLElement>) {
    if (uploading || pending || e.key !== "Escape" || e.nativeEvent.isComposing) return;
    e.stopPropagation();
    close();
  }
  return (
    <section
      ref={sectionRef}
      aria-labelledby={`${baseId}-h`}
      {...(popover && { role: "dialog", onKeyDown })}
      data-busy={popover && (uploading || pending !== null) ? true : undefined}
      className={
        popover
          ? "absolute inset-x-0 bottom-full z-20 mb-2 grid gap-3 rounded-xl " +
            "border border-border-control bg-surface-raised p-3 shadow-lg"
          : "cs-ops-card flex flex-col gap-4"
      }
    >
      <h2
        id={`${baseId}-h`}
        ref={headingRef}
        tabIndex={isPopover ? -1 : undefined}
        className="text-h4 font-semibold text-[var(--cs-ink)]"
      >
        {popover ? "Add a file" : "Files"}
      </h2>
      <UploadForm
        key={resetCount}
        busy={busy}
        droppedFile={drop.file}
        uploading={uploading}
        onCancel={popover ? close : undefined}
        onSubmit={(f, m) => {
          void runUpload(f, m);
        }}
      />
      {errorMessage !== null && (
        <div role="alert" className="text-small text-[var(--color-error-text)]">
          {errorMessage}
        </div>
      )}
      {files.length > 0 && (
        <ul aria-label="Attached files" className="flex flex-col gap-2">
          {files.map((row) => (
            <li key={row.id} className="flex flex-col gap-2 border-t border-[var(--cs-border)]">
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <FileBadges file={row} />
                </div>
                {row.state !== "replaced" && (
                  <Button
                    size="sm"
                    color="secondary"
                    isDisabled={busy}
                    onPress={() => {
                      setReplacingId(replacingId === row.id ? null : row.id);
                      setErrorMessage(null);
                    }}
                  >
                    Replace
                  </Button>
                )}
              </div>
              {row.state !== "replaced" && replacingId === row.id && (
                <UploadForm
                  busy={busy}
                  replaceId={row.id}
                  onSubmit={(f, m) => {
                    void runUpload(f, m, row.id);
                  }}
                  onCancel={() => {
                    setReplacingId(null);
                  }}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      <ModalOverlay
        isOpen={pending !== null}
        isDismissable={!uploading}
        onOpenChange={(isOpen) => {
          if (!isOpen && !uploading) setPending(null);
        }}
      >
        <Modal className="max-w-md">
          <Dialog aria-labelledby={`${baseId}-p`} className="flex flex-col gap-4 p-6">
            <h3 id={`${baseId}-p`} className="text-h4 font-semibold text-[var(--cs-ink)]">
              Make this chat private?
            </h3>
            <p className="text-body text-[var(--cs-ink)]">{LABEL_WOULD_RISE_NOTICE}</p>
            <div className="flex justify-end gap-2">
              <Button size="sm" color="secondary" isDisabled={busy} onPress={startSeparate}>
                Start a separate chat
              </Button>
              <Button size="sm" isDisabled={busy} onPress={confirm}>
                Turn this chat private
              </Button>
            </div>
          </Dialog>
        </Modal>
      </ModalOverlay>
    </section>
  );
}
