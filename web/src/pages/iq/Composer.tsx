import { File05 } from "@untitledui/icons";
import { useId, useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent, SyntheticEvent } from "react";
import { Label, TextArea, TextField } from "react-aria-components";
import { Button } from "@/components/base/buttons/button";
import { AttachPopover } from "./AttachPopover";
import { activeTrigger } from "./CommandMenus";
import { QueueTray } from "./QueueTray";
import type { ComposerProps, QueueTrayProps } from "./workbenchTypes";

export type { MenuAction } from "./workbenchTypes";

type DockProps = { attachment?: Parameters<typeof AttachPopover>[0]; queueTray?: QueueTrayProps };
const SPACE = /\s/;
const BOX_CLS =
  "max-h-48 min-h-12 w-full resize-none overflow-y-auto [field-sizing:content] px-1 py-2 " +
  "text-body text-[var(--cs-ink)] placeholder:text-[var(--cs-ink-muted)] focus:outline-none";

export function Composer({
  running,
  stopping = false,
  disabled = false,
  sendDisabled = false,
  value,
  onChange,
  onSend,
  onStop,
  menuOpen = false,
  menuListId,
  activeOptionId,
  onMenuAction,
  onCursorChange,
  onOpenAttach,
  onDropFile,
  onQueue,
  pickedSkillCount = 0,
  mode,
  onModeChange,
  attachment,
  queueTray,
}: ComposerProps & DockProps) {
  const [draft, setDraft] = useState("");
  const composingRef = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const attachTriggerRef = useRef<HTMLButtonElement>(null);
  const selectionRef = useRef<number | null>(null);
  const attachRef = useRef<HTMLDivElement>(null);
  const queueHintId = useId();
  const noticeId = useId();
  const text = value ?? draft;
  const busy = running || stopping;

  useLayoutEffect(() => {
    const caret = selectionRef.current;
    selectionRef.current = null;
    if (caret !== null) textareaRef.current?.setSelectionRange(caret, caret);
  }, [text]);

  function reportCursor(e: SyntheticEvent<HTMLTextAreaElement>) {
    onCursorChange?.(e.currentTarget.selectionStart);
  }

  function syncCursor(next: string, caret: number) {
    const locked = composingRef.current || attachRef.current?.querySelector("[data-busy]");
    if (attachment && !locked && activeTrigger(next, caret)) attachment.onClose();
    onCursorChange?.(caret);
  }

  function insertTrigger(trigger: "/" | "@") {
    const box = textareaRef.current;
    if (!box) return;
    const before = text.slice(0, box.selectionStart);
    const after = text.slice(box.selectionEnd);
    const prefix = before && !SPACE.test(before.slice(-1)) ? `${before} ` : before;
    const caret = prefix.length + 1;
    box.focus();
    const next = `${prefix}${trigger}${after && !SPACE.test(after[0] ?? "") ? " " : ""}${after}`;
    if (next === text) box.setSelectionRange(caret, caret);
    else selectionRef.current = caret;
    update(next, caret);
  }

  function update(next: string, caret = textareaRef.current?.selectionStart) {
    if (disabled) return;
    if (value === undefined) setDraft(next);
    onChange?.(next);
    if (caret !== undefined) syncCursor(next, caret);
  }

  function submit() {
    if (busy || disabled || sendDisabled) return;
    const trimmed = text.trim();
    if (!trimmed) return;
    if (value === undefined) setDraft("");
    onSend(trimmed);
  }

  function closeAttachment(restoreFocus?: boolean) {
    attachment?.onClose();
    if (!restoreFocus) return;
    const trigger = attachTriggerRef.current;
    (trigger?.disabled === false ? trigger : textareaRef.current)?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    const ev: { readonly keyCode?: number } = e;
    const k = e.key;
    const ime =
      e.nativeEvent.isComposing || k === "Process" || ev.keyCode === 229 || composingRef.current;
    const enter = k === "Enter" && !e.shiftKey;
    if (ime) {
      if (enter || (menuOpen && (k === "Tab" || k === "Escape"))) e.preventDefault();
      return;
    }
    if (onMenuAction && (menuOpen || enter || k === "Escape")) {
      const hit =
        k === "ArrowDown" || k === "ArrowUp"
          ? onMenuAction(k === "ArrowDown" ? "next" : "prev")
          : enter || k === "Tab"
            ? onMenuAction("pick") || (menuOpen && enter)
            : k === "Escape" && onMenuAction("close");
      if (hit) {
        e.preventDefault();
        if (k === "Escape") e.stopPropagation();
        return;
      }
    }
    if (enter) {
      e.preventDefault();
      submit();
    }
  }

  const form = (
    <form
      className="flex flex-col gap-2 rounded-2xl border border-border-control
        bg-surface-raised p-3 focus-within:border-[var(--cs-accent)]
        focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-[var(--cs-accent)]
        forced-colors:focus-within:outline-[Highlight]"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
      onDragOver={(e) => {
        if (onDropFile && e.dataTransfer.types.includes("Files")) e.preventDefault();
      }}
      onDrop={(e) => {
        if (!onDropFile || !e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        const file = e.dataTransfer.files[0];
        if (disabled || !file) return;
        onMenuAction?.("close");
        onDropFile(file);
      }}
    >
      <TextField
        value={text}
        onChange={update}
        isDisabled={disabled}
        className="flex flex-col gap-2"
      >
        <Label className="sr-only">Question</Label>
        <TextArea
          ref={textareaRef}
          rows={2}
          placeholder="Ask a question…"
          className={BOX_CLS}
          data-focus-target-quiet=""
          aria-autocomplete={menuListId ? "list" : undefined}
          aria-expanded={menuListId ? menuOpen : undefined}
          aria-controls={menuOpen ? menuListId : undefined}
          aria-activedescendant={menuOpen ? activeOptionId : undefined}
          onSelect={reportCursor}
          onKeyUp={reportCursor}
          onClick={reportCursor}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={(e) => {
            composingRef.current = false;
            syncCursor(e.currentTarget.value, e.currentTarget.selectionStart);
          }}
          onBlur={() => {
            composingRef.current = false;
          }}
          onKeyDown={onKeyDown}
        />
      </TextField>
      {busy && (
        <p id={noticeId} role="status" className="text-small text-text-small-strong">
          An answer is running. Stop it to send another.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-1">
        {(["/", "@"] as const).map((trigger) => (
          <Button
            key={trigger}
            size="sm"
            color="tertiary"
            isDisabled={disabled || (busy && (trigger === "/" || !onQueue))}
            onPress={() => {
              insertTrigger(trigger);
            }}
          >
            <span aria-hidden="true">{trigger}</span> {trigger === "/" ? "Skills" : "Topics"}
          </Button>
        ))}
        {onOpenAttach && (
          <Button
            size="sm"
            color="tertiary"
            iconLeading={File05}
            isDisabled={disabled}
            ref={attachTriggerRef}
            aria-expanded={Boolean(attachment)}
            onPress={() => {
              onMenuAction?.("close");
              onOpenAttach();
            }}
          >
            Attach file
          </Button>
        )}
        {pickedSkillCount > 0 && mode && onModeChange && (
          <select
            aria-label="Chain mode"
            className="min-h-8 rounded-lg border border-border-control
              bg-surface-card px-2 text-small"
            value={mode}
            disabled={disabled || busy}
            onChange={(e) => {
              const next = e.currentTarget.value;
              if (next === "auto" || next === "guided" || next === "grill") onModeChange(next);
            }}
          >
            <option value="auto">Auto</option>
            <option value="guided">Guided</option>
            <option value="grill">Grill</option>
          </select>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {busy && onStop && (
            <Button size="sm" color="secondary" isDisabled={stopping} onPress={onStop}>
              Stop
            </Button>
          )}
          {busy && onQueue && pickedSkillCount > 0 && (
            <span id={queueHintId} className="text-small text-text-small-strong">
              Remove skills to queue a follow-up
            </span>
          )}
          {busy && onQueue && (
            <Button
              size="sm"
              color="secondary"
              isDisabled={disabled || pickedSkillCount > 0 || !text.trim()}
              aria-describedby={pickedSkillCount > 0 ? queueHintId : undefined}
              onPress={() => {
                if (value === undefined) setDraft("");
                onQueue(text.trim());
              }}
            >
              Queue
            </Button>
          )}
          <Button
            type="submit"
            size="sm"
            isDisabled={busy || disabled || sendDisabled}
            aria-describedby={busy ? noticeId : undefined}
          >
            Send
          </Button>
        </div>
      </div>
    </form>
  );
  return (
    <div className="sticky bottom-0 z-10 min-w-0 [anchor-name:--iq-composer]">
      {queueTray && <QueueTray {...queueTray} />}
      <div ref={attachRef} className="contents">
        {attachment && <AttachPopover {...attachment} onClose={closeAttachment} />}
      </div>
      {form}
    </div>
  );
}
