import { useState, type ReactElement } from "react";
import { TraceButton } from "@/pages/library/parts/TraceControl";

/** A figure the reply holds no value for: the gap control opens the reason the reply wrote. */
export function GapMark({ name, reason }: { name: string; reason: string }): ReactElement {
  const [shown, setShown] = useState(false);
  return (
    <span className="relative -my-1 inline-flex items-center gap-1">
      <span aria-hidden="true">–</span>
      <TraceButton
        label={`${name}: gap`}
        status={{ state: "gap", count: 1 }}
        labelWithState={false}
        open={() => {
          setShown((was) => !was);
        }}
      />
      {shown && (
        <span
          role="status"
          className="absolute top-full right-0 z-10 w-72 rounded-ds-sm bg-surface-card px-3 py-2 text-caption whitespace-normal text-text-small-strong shadow-lg"
        >
          {reason}
        </span>
      )}
    </span>
  );
}
