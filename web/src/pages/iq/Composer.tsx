import { type KeyboardEvent, useId, useRef, useState } from "react";
import { Label, TextArea, TextField } from "react-aria-components";
import { Button } from "@/components/base/buttons/button";

export type MenuAction = "prev" | "next" | "pick" | "close";

const BOX_CLS =
  "w-full resize-y rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-2 text-body text-[var(--cs-ink)] " +
  "placeholder:text-[var(--cs-ink-muted)] focus:border-[var(--cs-accent)] focus:outline-none";

type Props = {
  running: boolean;
  stopping?: boolean;
  disabled?: boolean;
  sendDisabled?: boolean;
  value?: string;
  onChange?: (text: string) => void;
  onSend: (text: string) => void;
  onStop?: () => void;
  menuOpen?: boolean;
  menuListId?: string;
  activeOptionId?: string;
  onMenuAction?: (action: MenuAction) => boolean;
};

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
}: Props) {
  const [draft, setDraft] = useState("");
  const composingRef = useRef(false);
  const noticeId = useId();
  const text = value ?? draft;
  const busy = running || stopping;

  function update(next: string) {
    if (disabled) return;
    if (value === undefined) setDraft(next);
    onChange?.(next);
  }

  function submit() {
    if (busy || disabled || sendDisabled) return;
    const trimmed = text.trim();
    if (!trimmed) return;
    if (value === undefined) setDraft("");
    onSend(trimmed);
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
    if (menuOpen && onMenuAction) {
      const hit =
        k === "ArrowDown" || k === "ArrowUp"
          ? onMenuAction(k === "ArrowDown" ? "next" : "prev")
          : enter || k === "Tab"
            ? onMenuAction("pick") || k === "Enter"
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

  return (
    <form
      className="cs-ops-card flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <TextField
        value={text}
        onChange={update}
        isDisabled={disabled}
        className="flex flex-col gap-2"
      >
        <Label className="text-sm font-medium text-text-small-strong">Question</Label>
        <TextArea
          rows={3}
          placeholder="Ask a question…"
          className={BOX_CLS}
          aria-autocomplete={menuListId ? "list" : undefined}
          aria-expanded={menuListId ? menuOpen : undefined}
          aria-controls={menuOpen ? menuListId : undefined}
          aria-activedescendant={menuOpen ? activeOptionId : undefined}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={() => {
            composingRef.current = false;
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
      <div className="flex flex-wrap items-center justify-end gap-2">
        {busy && onStop && (
          <Button color="secondary" isDisabled={stopping} onPress={onStop}>
            Stop
          </Button>
        )}
        <Button
          type="submit"
          isDisabled={busy || disabled || sendDisabled}
          aria-describedby={busy ? noticeId : undefined}
        >
          Send
        </Button>
      </div>
    </form>
  );
}
