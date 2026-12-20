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
    if (value === undefined) setDraft(next);
    onChange?.(next);
  }

  function submit() {
    if (busy || disabled) return;
    const trimmed = text.trim();
    if (!trimmed) return;
    if (value === undefined) setDraft("");
    onSend(trimmed);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    const ev: { readonly keyCode?: number } = e;
    const ime =
      e.nativeEvent.isComposing || e.key === "Process" || ev.keyCode === 229 || composingRef.current;
    if (ime) {
      const blockMenuKey = menuOpen && (e.key === "Tab" || e.key === "Escape");
      if ((e.key === "Enter" && !e.shiftKey) || blockMenuKey) e.preventDefault();
      return;
    }
    if (menuOpen && onMenuAction) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (onMenuAction(e.key === "ArrowDown" ? "next" : "prev")) e.preventDefault();
        return;
      }
      if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
        if (onMenuAction("pick") || e.key === "Enter") e.preventDefault();
        return;
      }
      if (e.key === "Escape" && onMenuAction("close")) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <form
      className="cs-ops-card flex flex-col gap-3 shadow-none"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <TextField
        value={text}
        onChange={update}
        isDisabled={disabled}
        className="flex flex-col gap-1.5"
      >
        <Label className="text-sm font-medium text-[var(--cs-ink-secondary)]">Question</Label>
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
        <p id={noticeId} role="status" className="text-small text-[var(--cs-ink-secondary)]">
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
          isDisabled={busy || disabled}
          aria-describedby={busy ? noticeId : undefined}
        >
          Send
        </Button>
      </div>
    </form>
  );
}
