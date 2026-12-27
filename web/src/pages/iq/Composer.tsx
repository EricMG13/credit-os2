import { Check, File05, Lock01 } from "@untitledui/icons";
import { useId, useLayoutEffect, useRef, useState } from "react";
import type { ComponentProps, KeyboardEvent, ReactNode, SyntheticEvent } from "react";
import { Dialog, DialogTrigger, Label, Popover, TextArea, TextField } from "react-aria-components";
import { Button } from "@/components/base/buttons/button";
import { AttachPopover } from "./AttachPopover";
import { activeTrigger } from "./CommandMenus";
import { QueueTray } from "./QueueTray";
import { WEB_UNAVAILABLE } from "./refusals";
import type { ComposerProps as WorkbenchComposerProps } from "./workbenchTypes";

export type { MenuAction } from "./workbenchTypes";

import type { WorkspaceFlagsReply } from "./selectionTypes";

type DockProps = {
  attachment?: Parameters<typeof AttachPopover>[0];
  queueTray?: ComponentProps<typeof QueueTray>;
};
type ExtendedComposerProps = WorkbenchComposerProps & {
  cosEnabled?: boolean;
  onCosToggle?: (enabled: boolean) => void;
  webEnabled?: boolean;
  onWebToggle?: (enabled: boolean) => void;
  webLocked?: boolean;
  webLockReason?: string | null;
  queuedCount?: number;
  workspace?: WorkspaceFlagsReply;
  sourceNotice?: ReactNode;
};

const SPACE = /\s/;
const WORKFLOW_WORDS = /\b(?:stage|idea|issuer|publish|view[- ]first|plan|evidence|chain|draft)\b/i;
const MODEL_AVAILABILITY = {
  "Admin approval required": "Requires admin approval",
  "Unavailable on this connection": "Unavailable on this connection",
} as const;
const BOX_CLS =
  "max-h-48 min-h-12 w-full resize-none overflow-y-auto [field-sizing:content] px-1 py-2 " +
  "text-body text-[var(--cs-ink)] placeholder:text-[var(--cs-ink-muted)] focus:outline-none";
const STATUS_CLS = "rounded-full bg-surface-subtle px-2 py-1 text-small text-text-small-strong";
const SEARCH_TOGGLE = "min-h-8 min-w-8 border border-border-control";

function lockMessage(reason?: string | null) {
  const message = reason?.trim();
  if (!message) return "Private — web locked";
  return WORKFLOW_WORDS.test(message) ? "Web search locked" : message;
}

function ModelSelector({ activeModel, catalogAlternatives }: WorkspaceFlagsReply) {
  return (
    <DialogTrigger>
      <Button size="sm" color="tertiary" className="min-h-9">
        {activeModel.label}
      </Button>
      <Popover
        placement="top end"
        className="min-w-[280px] rounded-xl border border-border-control bg-surface-card p-2 shadow-2"
      >
        <Dialog aria-label="Model selector" className="grid gap-2 text-small outline-none">
          <div>
            <p className="px-2.5 pb-1 text-xs font-medium text-text-small-strong">Active model</p>
            <div className="rounded-lg border border-success-edge bg-action-subtle px-2.5 py-2">
              <p className="flex items-center justify-between gap-2 font-semibold text-text-primary">
                {activeModel.family}
                <Check aria-hidden="true" className="size-4 text-pastel-blue-ink" />
              </p>
              <p className="mt-0.5 text-xs text-pastel-blue-ink">
                {activeModel.vendor} {activeModel.route} · {activeModel.thinking} thinking
              </p>
            </div>
          </div>
          {Object.entries(MODEL_AVAILABILITY).map(([reason, title]) => {
            const models = catalogAlternatives.filter((model) => model.disabledReason === reason);
            if (!models.length) return null;
            return (
              <div key={reason} className="border-t border-border-subtle pt-2">
                <p className="flex items-center gap-1.5 px-2.5 pb-1 text-xs font-medium text-text-small-strong">
                  <Lock01 aria-hidden="true" className="size-3.5" />
                  {title}
                </p>
                <ul aria-label={title}>
                  {models.map(({ id, label }) => (
                    <li key={id}>
                      <button
                        type="button"
                        disabled
                        aria-disabled="true"
                        className="flex w-full cursor-not-allowed items-center justify-between gap-2
                          rounded-md px-2.5 py-1.5 whitespace-nowrap text-text-disabled"
                      >
                        {label}
                        <Lock01 aria-hidden="true" className="size-3.5 shrink-0" />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}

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
  cosEnabled,
  onCosToggle,
  webEnabled,
  onWebToggle,
  webLocked = false,
  webLockReason,
  queuedCount = 0,
  workspace,
  sourceNotice,
}: ExtendedComposerProps & DockProps) {
  const [draft, setDraft] = useState("");
  const composingRef = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const attachTriggerRef = useRef<HTMLButtonElement>(null);
  const selectionRef = useRef<number | null>(null);
  const attachRef = useRef<HTMLDivElement>(null);
  const queueHintId = useId();
  const noticeId = useId();
  const webLockId = useId();
  const text = value ?? draft;
  const busy = running || stopping;
  const showSearchOptions =
    cosEnabled !== undefined ||
    webEnabled !== undefined ||
    Boolean(onCosToggle || onWebToggle) ||
    webLocked;
  const creditOsOn = cosEnabled ?? true;
  const effectiveWeb = !webLocked && (webEnabled ?? false);
  const lockReason = webLocked ? lockMessage(webLockReason) : null;
  const hasQueued = queuedCount > 0;
  const showOptionsRow = showSearchOptions || hasQueued;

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
    (trigger && !trigger.disabled ? trigger : textareaRef.current)?.focus();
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
        bg-surface-raised p-3 has-[textarea:focus-visible]:outline-2
        has-[textarea:focus-visible]:outline-offset-2 has-[textarea:focus-visible]:outline-focus
        forced-colors:has-[textarea:focus-visible]:outline-[Highlight]"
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
      {workspace && !workspace.previewSendEnabled && (
        <p
          role="status"
          className="-mx-3 -mt-3 flex items-center gap-1.5 rounded-t-[15px] border-b
            border-border-subtle bg-surface-subtle px-3 py-1.5 text-xs text-text-small-strong"
        >
          <Lock01 aria-hidden="true" className="size-3.5 shrink-0" />
          Sending is disabled in this preview.
        </p>
      )}
      {sourceNotice}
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
      {showOptionsRow && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border-hairline pt-2">
          {showSearchOptions && (
            <div role="group" aria-label="Search options" className="flex flex-wrap gap-1">
              <Button
                type="button"
                size="sm"
                color={creditOsOn ? "action-subtle" : "tertiary"}
                className={SEARCH_TOGGLE}
                aria-pressed={creditOsOn}
                isDisabled={disabled || !onCosToggle}
                iconTrailing={creditOsOn ? Check : undefined}
                onPress={() => {
                  onCosToggle?.(!creditOsOn);
                }}
              >
                Credit OS
              </Button>
              <Button
                type="button"
                size="sm"
                color={effectiveWeb ? "action-subtle" : "tertiary"}
                className={`${SEARCH_TOGGLE}${webLocked ? " border-dashed opacity-70" : ""}`}
                aria-pressed={effectiveWeb}
                aria-describedby={webLocked ? webLockId : undefined}
                isDisabled={disabled || webLocked || !onWebToggle}
                iconTrailing={effectiveWeb ? Check : undefined}
                onPress={() => {
                  if (!webLocked) onWebToggle?.(!effectiveWeb);
                }}
              >
                Web search
              </Button>
            </div>
          )}
          {lockReason && (
            <div className="flex min-w-0 flex-wrap items-center gap-x-1 text-text-small-strong">
              <span
                id={webLockId}
                role="status"
                title={lockReason}
                className="inline-flex min-w-0 items-center gap-1 text-small"
              >
                <Lock01 aria-hidden="true" className="size-4 shrink-0" />
                {lockReason}
              </span>
              {lockReason === WEB_UNAVAILABLE && (
                <span className="text-caption">An Admin can enable it.</span>
              )}
            </div>
          )}
          {!creditOsOn && effectiveWeb && <span className={STATUS_CLS}>General chat mode</span>}
          {hasQueued && (
            <span role="status" className={`${STATUS_CLS} tabular-nums`}>
              {queuedCount} queued
            </span>
          )}
        </div>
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
            aria-label={showSearchOptions ? "Skill mode" : "Chain mode"}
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
        {workspace && <ModelSelector {...workspace} />}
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
