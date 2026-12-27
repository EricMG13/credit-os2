import { Fragment, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent, RefObject } from "react";
import { SearchLg, XClose } from "@untitledui/icons";
import { motion, useReducedMotionConfig } from "motion/react";
import { ENVELOPE } from "@/motion/tokens";

type PaletteGroup =
  | "Destinations"
  | "Actions"
  | "Issuers"
  | "Watchlists"
  | "Saved Views"
  | "Coverage"
  | "Channels"
  | "Signal"
  | "Evidence";

export type PaletteDestination = {
  id: string;
  label: string;
  href: string;
  group: PaletteGroup;
  detail?: string;
  keywords?: string;
  onSelect?: () => void;
};

const PALETTE_GROUPS: readonly PaletteGroup[] = [
  "Destinations",
  "Actions",
  "Issuers",
  "Watchlists",
  "Saved Views",
  "Coverage",
  "Channels",
  "Signal",
  "Evidence",
];

const SEARCH_TYPES: Record<PaletteGroup, string> = {
  Destinations: "destinations",
  Actions: "destinations",
  Issuers: "issuers",
  Watchlists: "watchlists",
  "Saved Views": "saved views",
  Coverage: "Coverage tools",
  Channels: "Signal channels",
  Signal: "Signal headlines",
  Evidence: "destinations",
};
const SEARCH_LIST = new Intl.ListFormat("en-GB", { type: "conjunction" });

/** Platform modifier key label, detected once: `⌘` on Apple platforms, `Ctrl` elsewhere. */
const detectModKey = (): string => {
  if (typeof navigator === "undefined") return "Ctrl";
  const uaData = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData;
  const platform = uaData?.platform ?? navigator.userAgent;
  return /mac|iphone|ipad|ipod/i.test(platform) ? "⌘" : "Ctrl";
};
export const MOD_KEY_LABEL = detectModKey();

/** A row of separate key caps. */
export function KeyCaps({ keys }: { keys: readonly string[] }) {
  return (
    <span className="cs-keycaps" aria-hidden="true">
      {keys.map((key) => (
        <kbd key={key} className="cs-kbd">
          {key}
        </kbd>
      ))}
    </span>
  );
}

/** Shell destinations are local paths, queries or hash routes. */
export function safeHref(href: string): string {
  const local = /^(?:[?#]|\/(?![/\\]))/u.test(href);
  const hasControl = Array.from(href).some(
    (char) => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127,
  );
  return local && !hasControl ? href : "#";
}

const WORD_BOUNDARY = /[^\p{L}\p{N}]+/u;

function hasWordPrefixes(text: string, tokens: readonly string[]) {
  const words = text.split(WORD_BOUNDARY);
  return tokens.every((token) => words.some((word) => word.startsWith(token)));
}

function rankMatch(
  item: PaletteDestination,
  query: string,
  tokens: readonly string[],
  wordStartPhrase?: RegExp,
) {
  const label = item.label.trim().toLowerCase();
  if (!query || label === query) return 0;
  const labelPrefixes = hasWordPrefixes(label, tokens);
  if (!wordStartPhrase || labelPrefixes) {
    if (label.startsWith(query)) return 1;
    if (wordStartPhrase ? wordStartPhrase.test(label) : label.includes(query)) return 2;
  }
  if (labelPrefixes) return 3;

  const haystack =
    `${label} ${item.group} ${item.detail ?? ""} ${item.keywords ?? ""}`.toLowerCase();
  if (hasWordPrefixes(haystack, tokens)) return 4;
  return !wordStartPhrase && haystack.includes(query) ? 5 : undefined;
}

const closeDialog = (
  dialog: HTMLDialogElement | null,
  wasOpen: { current: boolean },
  prevFocus: { current: HTMLElement | null },
  fallback?: HTMLElement | null,
) => {
  if (dialog && typeof dialog.close === "function" && dialog.open) dialog.close();
  else dialog?.removeAttribute("open");
  wasOpen.current = false;
  const prev = prevFocus.current;
  prevFocus.current = null;
  const target = prev && prev.isConnected && !dialog?.contains(prev) ? prev : fallback;
  if (target?.isConnected) target.focus();
};

type Props = {
  open: boolean;
  onClose: () => void;
  items: readonly PaletteDestination[];
  notice?: string;
  onSelect?: (item: PaletteDestination) => void;
  triggerRef?: RefObject<HTMLElement | null>;
};

/** Top-layer `<dialog>` command palette with combobox/listbox ARIA and focus restoration. */
export function CommandPalette({ open, onClose, items, notice, onSelect, triggerRef }: Props) {
  const headingId = useId();
  const listId = useId();
  const searchDescriptionId = `${listId}-search-description`;
  const highlightId = useId();
  const reduceMotion = useReducedMotionConfig();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const prevFocus = useRef<HTMLElement | null>(null);
  const linkRefs = useRef(new Map<string, HTMLAnchorElement>());
  const wasOpen = useRef(false);
  const [prevOpen, setPrevOpen] = useState(open);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  if (open !== prevOpen) {
    setPrevOpen(open);
    setQuery("");
    setActiveIndex(0);
  }

  const filtered = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    const tokens = normalized.split(/\s+/);
    const wordStartPhrase =
      tokens.length > 1
        ? new RegExp(
            "(?:^|" +
              WORD_BOUNDARY.source +
              ")" +
              normalized.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&"),
            "u",
          )
        : undefined;
    const found = items.flatMap((item) => {
      const rank = rankMatch(item, normalized, tokens, wordStartPhrase);
      return rank === undefined ? [] : [{ item, rank }];
    });
    return PALETTE_GROUPS.flatMap((group) =>
      found
        .filter(({ item }) => item.group === group)
        .sort((first, second) => first.rank - second.rank)
        .map(({ item }) => item),
    );
  }, [items, query]);
  const searchTypes = useMemo(() => {
    const groups = new Set(items.map((item) => item.group));
    const types = PALETTE_GROUPS.filter((group) => groups.has(group)).map(
      (group) => SEARCH_TYPES[group],
    );
    return [...new Set(types)];
  }, [items]);
  const additionalTypes = searchTypes.slice(3);
  const visibleTypes =
    additionalTypes.length > 0 ? [...searchTypes.slice(0, 3), "more"] : searchTypes;
  const searchLabel = visibleTypes.length ? `Search ${SEARCH_LIST.format(visibleTypes)}` : "Search";
  const searchDescription = additionalTypes.length
    ? `Also search ${SEARCH_LIST.format(additionalTypes)}.`
    : undefined;
  const hasResults = open && filtered.length > 0;
  const clampedIndex = hasResults ? Math.min(activeIndex, filtered.length - 1) : -1;
  const activeItem = clampedIndex >= 0 ? filtered[clampedIndex] : undefined;

  const close = useCallback(() => {
    onClose();
    closeDialog(dialogRef.current, wasOpen, prevFocus, triggerRef?.current);
  }, [onClose, triggerRef]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !wasOpen.current) {
      const activeElement = document.activeElement;
      prevFocus.current =
        activeElement instanceof HTMLElement && !dialog.contains(activeElement)
          ? activeElement
          : null;
      wasOpen.current = true;
      if (typeof dialog.showModal !== "function") dialog.setAttribute("open", "");
      else if (!dialog.open) dialog.showModal();
      inputRef.current?.focus();
    } else if (!open && wasOpen.current) {
      closeDialog(dialog, wasOpen, prevFocus, triggerRef?.current);
    }
    const handleBackdropClick = (event: MouseEvent) => {
      if (event.target === dialog) close();
    };
    const handleCancel = (event: Event) => {
      event.preventDefault();
      close();
    };
    dialog.addEventListener("click", handleBackdropClick);
    dialog.addEventListener("cancel", handleCancel);
    return () => {
      dialog.removeEventListener("click", handleBackdropClick);
      dialog.removeEventListener("cancel", handleCancel);
    };
  }, [open, triggerRef, close]);

  const activeId = activeItem?.id;
  useEffect(() => {
    const node = open && activeId ? linkRefs.current.get(activeId) : undefined;
    if (typeof node?.scrollIntoView === "function") node.scrollIntoView({ block: "nearest" });
  }, [open, activeId]);

  const handleInputKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    const count = filtered.length;
    if ((event.key === "ArrowDown" || event.key === "ArrowUp") && count > 0) {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : count - 1;
      setActiveIndex((index) => (Math.min(index, count - 1) + step) % count);
    } else if (event.key === "Enter" && activeItem) {
      event.preventDefault();
      linkRefs.current.get(activeItem.id)?.click();
    }
  };

  const optionId = (index: number) => `${listId}-opt-${String(index)}`;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={headingId}
      aria-modal="true"
      className="cs-dialog"
      onKeyDown={(event) => {
        if (event.key === "Tab" && !event.altKey && !event.ctrlKey && !event.metaKey) {
          event.preventDefault();
          const next = event.target === inputRef.current ? closeRef : inputRef;
          next.current?.focus();
          return;
        }
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        close();
      }}
    >
      <div className="flex max-h-[min(518px,calc(100vh-122px))] flex-col">
        <h2 id={headingId} className="sr-only">
          Command palette
        </h2>
        {searchDescription && (
          <span id={searchDescriptionId} hidden>
            {searchDescription}
          </span>
        )}
        <div className="cs-palette-search flex items-center gap-2.5 border-b border-[var(--cs-border)] px-3.5 py-3">
          <SearchLg aria-hidden className="size-4 shrink-0 text-[var(--cs-ink-muted)]" />
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded={hasResults}
            aria-controls={hasResults ? listId : undefined}
            aria-activedescendant={clampedIndex >= 0 ? optionId(clampedIndex) : undefined}
            aria-label={searchLabel}
            aria-describedby={searchDescription ? searchDescriptionId : undefined}
            placeholder={searchLabel}
            value={query}
            onChange={(event) => {
              setQuery(event.currentTarget.value);
              setActiveIndex(0);
            }}
            onKeyDown={handleInputKeyDown}
            className="cs-palette-input"
          />
          <button
            ref={closeRef}
            type="button"
            onClick={close}
            aria-label="Close command palette"
            className="cs-palette-close"
          >
            <XClose aria-hidden className="size-4 text-[var(--cs-ink-muted)]" />
          </button>
        </div>
        {open && notice && (
          <div
            role="status"
            className="border-b border-border-hairline bg-surface-subtle px-3.5 py-2 text-small text-text-small-strong"
          >
            {notice}
          </div>
        )}
        {!open ? null : !hasResults ? (
          <p
            className="m-0 px-3.5 py-5 text-center text-[13.5px] text-[var(--cs-ink-secondary)]"
            role="status"
          >
            No matching destinations.
          </p>
        ) : (
          <ul
            id={listId}
            role="listbox"
            aria-label="Destinations"
            // A short fade at the clipped bottom edge, so a row never ends mid-text.
            className="cs-palette-list [mask-image:linear-gradient(to_bottom,black_calc(100%-12px),transparent)]"
          >
            {filtered.map((item, index) => (
              <Fragment key={item.id}>
                {filtered[index - 1]?.group !== item.group && (
                  <li role="presentation" className="cs-palette-heading">
                    {item.group}
                  </li>
                )}
                <li role="presentation" className="flex">
                  <a
                    id={optionId(index)}
                    ref={(node) => {
                      if (node) linkRefs.current.set(item.id, node);
                      else linkRefs.current.delete(item.id);
                    }}
                    role="option"
                    aria-selected={index === clampedIndex}
                    href={safeHref(item.href)}
                    tabIndex={-1}
                    onMouseDown={(event) => {
                      event.preventDefault();
                    }}
                    onMouseEnter={() => {
                      setActiveIndex(index);
                    }}
                    onFocus={() => {
                      setActiveIndex(index);
                    }}
                    onClick={(event) => {
                      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
                      if (item.onSelect || onSelect) {
                        event.preventDefault();
                        if (item.onSelect) item.onSelect();
                        else onSelect?.(item);
                      }
                      close();
                    }}
                    className={`cs-palette-option${index === clampedIndex ? " is-active" : ""}`}
                  >
                    {index === clampedIndex && (
                      <motion.span
                        aria-hidden="true"
                        data-motion
                        className="cs-palette-highlight"
                        layoutId={reduceMotion ? undefined : highlightId}
                        layoutDependency={activeId}
                        initial={false}
                        transition={ENVELOPE}
                      />
                    )}
                    <span className="flex min-w-0 flex-col">
                      <span>{item.label}</span>
                      {item.detail && <span className="cs-palette-detail">{item.detail}</span>}
                    </span>
                    <span className="sr-only">, {item.group}</span>
                  </a>
                </li>
              </Fragment>
            ))}
          </ul>
        )}
        <div className="cs-palette-footer" aria-hidden="true">
          <span className="cs-palette-hint">
            <KeyCaps keys={["↑", "↓"]} /> move
          </span>
          <span className="cs-palette-hint">
            <KeyCaps keys={["↵"]} /> open
          </span>
          <span className="cs-palette-hint">
            <KeyCaps keys={["Esc"]} /> close
          </span>
        </div>
      </div>
    </dialog>
  );
}
