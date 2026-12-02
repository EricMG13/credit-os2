import { useEffect, useRef, useState, type ReactElement } from "react";
import { TraceButton } from "@/pages/library/parts/TraceControl";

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
  useEffect(() => {
    if (!shown) return;
    // Focus moves into the dialog so its words are announced; Escape returns it to the control.
    dialog.current?.focus();
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent && event.key !== "Escape") return;
      if (event instanceof PointerEvent && host.current?.contains(event.target as Node)) return;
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
      {shown && (
        <span
          ref={dialog}
          tabIndex={-1}
          role="dialog"
          aria-label={label}
          className="absolute top-full right-0 z-10 w-72 rounded-ds-sm bg-surface-card px-3 py-2 outline-focus-ring focus-visible:outline-2 text-caption whitespace-normal text-text-small-strong shadow-lg"
        >
          {([] as readonly string[]).concat(text).map((line) => (
            <span key={line} className="block">
              {line}
            </span>
          ))}
        </span>
      )}
    </span>
  );
}
