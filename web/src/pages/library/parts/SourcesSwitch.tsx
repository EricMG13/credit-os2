import { useSyncExternalStore } from "react";
import { SwitchButton, SwitchField } from "react-aria-components";

// Show sources is kept in memory for the session, so moving between a run's pages keeps it.
let sourcesOn = false;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The session's Show sources state and its setter, shared by every run frame. */
export function useSourcesOn(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, () => sourcesOn);
  return [
    on,
    (next) => {
      sourcesOn = next;
      listeners.forEach((listener) => {
        listener();
      });
    },
  ];
}

/** The page-level "Show sources" switch (Untitled UI toggle look); the kit's toggle replaces this file. */
export function SourcesSwitch({
  isSelected,
  onChange,
  label = "Show sources",
}: {
  isSelected: boolean;
  onChange: (on: boolean) => void;
  label?: string;
}) {
  return (
    <SwitchField isSelected={isSelected} onChange={onChange}>
      <SwitchButton className="group inline-flex min-h-7 cursor-pointer items-center gap-2 max-[480px]:min-h-11 text-small font-medium text-text-secondary outline-hidden">
        <span className="flex h-5 w-9 flex-none rounded-ds-full bg-border-control p-0.5 transition-colors duration-150 group-selected:bg-action group-focus-visible:ring-2 group-focus-visible:ring-focus group-focus-visible:ring-offset-2 motion-reduce:transition-none">
          <span className="size-4 rounded-ds-full bg-surface-card group-selected:bg-text-on-action shadow-sm transition-transform duration-150 group-selected:translate-x-4 motion-reduce:transition-none" />
        </span>
        {label}
      </SwitchButton>
    </SwitchField>
  );
}
