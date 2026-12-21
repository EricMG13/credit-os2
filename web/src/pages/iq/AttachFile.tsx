import { useEffect, useId, useRef, useState } from "react";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { attachFile, type Failure, type SessionReply } from "./api";
import { isFailure, LABEL_WOULD_RISE_NOTICE } from "./refusals";

type AttachedFile = SessionReply["files"][number];
type FileMark = "public" | "private";
type Pending = { file: File; mark: FileMark | ""; rev: number; replaces?: number };
const MARKS = ["public", "private"] as const;

function UploadForm(p: {
  busy: boolean;
  replaceId?: number;
  onSubmit: (file: File, mark: FileMark | "") => void;
  onCancel?: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [mark, setMark] = useState<FileMark | "">("");
  const inputId = useId();
  const radioName = `${inputId}-mark`;
  return (
    <form
      className="flex flex-wrap items-center gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (file && !p.busy) p.onSubmit(file, mark);
      }}
    >
      <label htmlFor={inputId} className="text-small font-medium text-text-small-strong">
        {p.replaceId === undefined ? "Attach file" : "Replacement file"}
      </label>
      <input
        id={inputId}
        type="file"
        disabled={p.busy}
        className="min-h-8 max-w-full text-small text-[var(--cs-ink)] file:mr-2 file:min-h-8 file:rounded-[var(--cs-radius-control)] file:border file:border-[var(--cs-border-control)] file:bg-[var(--cs-surface)] file:px-3 file:text-small file:font-medium file:text-[var(--cs-ink)] disabled:file:bg-[var(--cs-surface-muted)] disabled:file:text-text-disabled"
        onChange={(e) => {
          setFile(e.target.files?.[0] ?? null);
        }}
      />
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
        <Button size="sm" color="secondary" isDisabled={p.busy} onPress={p.onCancel}>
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

export function AttachFile(p: {
  sessionId: string;
  rev: number;
  files: readonly AttachedFile[];
  disabled?: boolean;
  onUploaded: (result: AttachedFile & { rev: number; replaces?: number }) => void;
  onSessionError?: (failure: Failure) => boolean;
  onNavigate?: (path: string) => void;
}) {
  const [resetCount, setResetCount] = useState(0);
  const [replacingId, setReplacingId] = useState<number | null>(null);
  const [uploading, setUploading] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const epochRef = useRef(0);
  useEffect(() => {
    return () => {
      epochRef.current += 1;
    };
  }, [p.sessionId]);
  const baseId = useId();
  const busy = Boolean(p.disabled) || uploading;

  async function runUpload(
    file: File,
    mark: FileMark | "",
    replaces?: number,
    accept = false,
    rev = p.rev,
  ) {
    const token = epochRef.current;
    setUploading(true);
    setErrorMessage(null);
    try {
      const reply = await attachFile(p.sessionId, file, file.name, mark, rev, replaces, accept);
      if (epochRef.current !== token) return;
      setPending(null);
      if (replaces === undefined) setResetCount((n) => n + 1);
      else setReplacingId(null);
      p.onUploaded({ ...reply, replaces });
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      if (isFailure(error) && error.status === 409 && error.error === "label_would_rise") {
        setPending({ file, mark, rev, replaces });
        return;
      }
      setPending(null);
      if (isFailure(error) && p.onSessionError?.(error)) return;
      if (!isFailure(error)) console.warn("IQ file upload failed", error);
      setErrorMessage(isFailure(error) ? error.message : "Could not attach this file.");
    } finally {
      if (epochRef.current === token) setUploading(false);
    }
  }

  const startSeparate = () => {
    setPending(null);
    if (p.onNavigate) p.onNavigate("/iq");
    else window.history.pushState(null, "", "/iq");
  };
  const confirm = () => {
    if (!pending || busy) return;
    void runUpload(pending.file, pending.mark, pending.replaces, true, pending.rev);
  };
  return (
    <section aria-labelledby={`${baseId}-h`} className="cs-ops-card flex flex-col gap-4">
      <h2 id={`${baseId}-h`} className="text-h4 font-semibold text-[var(--cs-ink)]">
        Files
      </h2>
      <UploadForm
        key={resetCount}
        busy={busy}
        onSubmit={(f, m) => {
          void runUpload(f, m);
        }}
      />
      {errorMessage !== null && (
        <div role="alert" className="text-small text-[var(--color-error-text)]">
          {errorMessage}
        </div>
      )}
      {p.files.length > 0 && (
        <ul aria-label="Attached files" className="flex flex-col gap-2">
          {p.files.map((row) => (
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
