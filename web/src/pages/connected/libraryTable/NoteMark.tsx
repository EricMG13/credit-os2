import { useEffect, useLayoutEffect, useRef, useState, type ReactElement } from "react";
import { createPortal } from "react-dom";
import { TraceButton } from "@/pages/library/parts/TraceControl";

const placeDialog = (anchor: HTMLElement, panel: HTMLElement) => {
  const rect = anchor.getBoundingClientRect();
  const pr = panel.getBoundingClientRect();
  const w = pr.width || 288;
  const h = pr.height;
  const pad = 8;
  const left = Math.min(Math.max(pad, rect.right - w), Math.max(pad, window.innerWidth - w - pad));
  const below = rect.bottom + 4;
  const above = rect.top - h - 4;
  const rawTop = below + h <= window.innerHeight - pad || above < pad ? below : above;
  const top = Math.min(Math.max(pad, rawTop), Math.max(pad, window.innerHeight - h - pad));
  panel.style.left = `${String(Math.round(left))}px`;
  panel.style.top = `${String(Math.round(top))}px`;
};

/**
 * A trace control that carries words, not a source: a gap the reply states, a note on a figure, or
 * a Calendar that could not be read. The control is an inline toggle that reports its expanded
 * state (no popup is announced); its words show in a small panel under it, which closes on Escape
 * and on a press outside; `dash` draws the `–` of a missing value beside it.
 */
export function NoteMark({
  label,
  text,
  state,
  dash = false,
}: {
  label: string;
  text: string | readonly string[];
  state: "gap" | "note";
  dash?: boolean;
}): ReactElement {
  const [shown, setShown] = useState(false);
  const host = useRef<HTMLSpanElement>(null);
  const dialog = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    if (!shown) return;
    const place = () => {
      if (host.current && dialog.current) placeDialog(host.current, dialog.current);
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [shown]);
  useEffect(() => {
    if (!shown) return;
    // Focus moves into the dialog so its words are announced; Escape returns it to the control.
    dialog.current?.focus();
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent && event.key !== "Escape") return;
      const target = event.target instanceof Node ? event.target : null;
      if (
        event.type === "pointerdown" &&
        target &&
        (host.current?.contains(target) || dialog.current?.contains(target))
      )
        return;
      setShown(false);
      if (event instanceof KeyboardEvent) host.current?.querySelector("button")?.focus();
    };
    document.addEventListener("keydown", close);
    document.addEventListener("pointerdown", close);
    return () => {
      document.removeEventListener("keydown", close);
      document.removeEventListener("pointerdown", close);
    };
  }, [shown]);
  const panel = shown ? (
    <span
      ref={dialog}
      tabIndex={-1}
      role="dialog"
      aria-label={label}
      className="fixed top-2 left-2 z-50 w-72 rounded-ds-sm border border-border-subtle bg-surface-card px-3 py-2 text-caption whitespace-normal text-text-small-strong shadow-2 outline-focus-ring focus-visible:outline-2"
    >
      {([] as readonly string[]).concat(text).map((line) => (
        <span key={line} className="block">
          {line}
        </span>
      ))}
    </span>
  ) : null;
  return (
    <span ref={host} className="relative inline-flex items-center gap-1">
      {dash && <span aria-hidden="true">–</span>}
      <TraceButton
        label={label}
        status={{ state, count: 1 }}
        labelWithState={false}
        opens="inline"
        expanded={shown}
        open={() => {
          setShown((was) => !was);
        }}
      />
      {panel && (typeof document !== "undefined" ? createPortal(panel, document.body) : panel)}
    </span>
  );
}
