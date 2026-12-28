import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { SearchLg } from "@untitledui/icons";
import { notesApi } from "../pages/connected/api/notesApi";
import { useResource } from "../pages/connected/useResource";
import { readPreference, useTheme, writePreference } from "../shell/theme";
import { NavigationRail, railLinks } from "../shell/NavigationRail";
import type { Shell } from "../shell/Shell";
import {
  CommandPalette,
  KeyCaps,
  MOD_KEY_LABEL,
  safeHref,
  type PaletteDestination,
} from "./CommandPalette";

const DENSITY_KEY = "credit-os:density";
const PIN_KEY = "credit-os:navigation-pinned";

const QuickItemsContext = createContext<((items: readonly PaletteDestination[]) => void) | null>(
  null,
);

const HasSignalContext = createContext(false);

/** Whether the hosting ConnectedApp explicitly offers Signal. */
export function useHasSignal(): boolean {
  return useContext(HasSignalContext);
}

const HasIqContext = createContext(false);
const LiveIqContext = createContext(true);
const NavigateDraft = createContext<((path: string) => void) | undefined>(undefined);
const draftHref = (id: number) => `/iq?mode=note&noteId=${String(id)}`;

export function DraftLink({ id, children }: { id: number; children: ReactNode }) {
  const navigate = useContext(NavigateDraft);
  return (
    <a
      href={draftHref(id)}
      className="text-small text-text-link hover:underline"
      onClick={(event) => {
        if (
          !navigate ||
          event.button ||
          event.ctrlKey ||
          event.metaKey ||
          event.shiftKey ||
          event.altKey
        )
          return;
        event.preventDefault();
        navigate(draftHref(id));
      }}
    >
      {children}
    </a>
  );
}

/** Whether the hosting shell offers Research Notes. */
export function useHasIq(): boolean {
  return useContext(HasIqContext);
}

/** Whether the shell can contact the Research Notes service. */
export function useLiveIq(): boolean {
  return useContext(LiveIqContext);
}

export function AskInResearchNotes({ issuer, prompt }: { issuer?: string; prompt: string }) {
  const query = new URLSearchParams();
  if (issuer) query.set("issuer", issuer);
  query.set("prompt", prompt);
  return (
    <a
      href={`/iq?${query.toString()}`}
      className={
        "inline-flex min-h-8 w-fit items-center rounded-ds-xs text-small font-medium " +
        "text-text-link hover:underline focus-visible:outline-2 " +
        "focus-visible:outline-offset-2 focus-visible:outline-focus"
      }
    >
      Ask in Research Notes
    </a>
  );
}

/** Registers page-specific destinations (such as loaded issuers) into CleanShell's CommandPalette. */
export function useRegisterQuickItems(items: readonly PaletteDestination[]) {
  const register = useContext(QuickItemsContext);
  useEffect(() => {
    if (!register) return;
    register(items);
    return () => {
      register([]);
    };
  }, [register, items]);
}

const isPaletteShortcut = (event: globalThis.KeyboardEvent) => {
  if (event.repeat || event.altKey || event.shiftKey) return false;
  if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k") return false;
  const target = event.target;
  if (!event.ctrlKey || event.metaKey || !(target instanceof HTMLElement)) return true;
  if (target.closest(".cs-dialog")) return true;
  return !(target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
};

type Props = ComponentProps<typeof Shell> & {
  iq?: boolean;
  liveIq?: boolean;
  navigateDraft?: (path: string) => void;
  quickItems?: readonly PaletteDestination[];
  paletteNotice?: string;
  headerExtra?: ReactNode;
  onPaletteOpenChange?: (open: boolean) => void;
};

/** Connected workspace chrome; the page still scrolls in the window. */
export function CleanShell(props: Props) {
  const mainRef = useRef<HTMLElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [compact, setCompact] = useState(() => readPreference(DENSITY_KEY) === "compact");
  const [theme, setTheme] = useTheme();
  const [pinned, setPinned] = useState(() => readPreference(PIN_KEY) === "true");
  const [registeredItems, setRegisteredItems] = useState<readonly PaletteDestination[]>([]);

  const { sections, action, quickItems, onPaletteOpenChange, navigateDraft, liveIq = true } = props;
  const links = useMemo(() => railLinks(sections), [sections]);
  const hasSignal = Boolean(sections?.some((entry) => entry.area === "signal"));
  // ConnectedApp publishes IQ access through its navigation sections.
  const iq = props.iq ?? sections?.some((entry) => entry.area === "iq");
  const drafts = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (!iq || !liveIq || !paletteOpen) return [];
        const { notes } = await notesApi.list(undefined, signal);
        return notes.filter(({ status }) => status === "draft");
      },
      [iq, liveIq, paletteOpen],
    ),
  );
  const paletteItems = useMemo<PaletteDestination[]>(
    () => [
      ...[...links.primary, ...links.utilities, ...links.admin].map((navItem) => ({
        id: `nav-${navItem.area}`,
        label: navItem.label,
        href: navItem.href,
        group: "Destinations" as const,
        // The run list is also called Run activity on its page and in the drawer (E-SH-04).
        ...(navItem.area === "run" ? { keywords: "run activity" } : {}),
      })),
      ...(action
        ? [
            {
              id: "action-start-run",
              ...action,
              group: "Actions" as const,
              detail: "Prepare and submit a run",
            },
          ]
        : []),
      ...(quickItems ?? []),
      ...registeredItems,
      ...(drafts.value ?? []).map(({ id, title }) => ({
        id: `draft-note-${String(id)}`,
        label: title,
        href: draftHref(id),
        onSelect:
          navigateDraft &&
          (() => {
            navigateDraft(draftHref(id));
          }),
        group: "Destinations" as const,
        detail: "Research note draft",
      })),
    ],
    [links, action, quickItems, registeredItems, drafts.value, navigateDraft],
  );

  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (
        !event.defaultPrevented &&
        !document.querySelector(
          '[role="dialog"]:not([hidden]):not(.cs-dialog), dialog[open]:not(.cs-dialog)',
        ) &&
        isPaletteShortcut(event)
      ) {
        event.preventDefault();
        setPaletteOpen((prevOpen) => !prevOpen);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  useEffect(() => {
    onPaletteOpenChange?.(paletteOpen);
  }, [onPaletteOpenChange, paletteOpen]);

  const closePalette = useCallback(() => {
    setPaletteOpen(false);
  }, []);

  return (
    <div className="cs-root" data-density={compact ? "compact" : "comfortable"}>
      <a
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          mainRef.current?.focus();
        }}
        className="cs-skip-link"
      >
        Skip to content
      </a>
      <NavigationRail
        links={links}
        current={props.current}
        pinned={pinned}
        togglePinned={() => {
          writePreference(PIN_KEY, String(!pinned));
          setPinned(!pinned);
        }}
        compact={compact}
        toggleDensity={() => {
          writePreference(DENSITY_KEY, compact ? "comfortable" : "compact");
          setCompact(!compact);
        }}
        theme={theme}
        setTheme={setTheme}
        account={props.account}
        symbol={props.symbol ?? "./symbol.svg"}
      />
      <div className="cs-workspace">
        <header className="cs-topbar">
          <button
            ref={triggerRef}
            type="button"
            onClick={() => {
              setPaletteOpen(true);
            }}
            title="Open command palette"
            aria-keyshortcuts="Meta+K Control+K"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            className="cs-util-btn cs-search min-h-8 min-w-8 outline-focus focus-visible:outline-2"
          >
            <SearchLg aria-hidden className="size-4 shrink-0 text-[var(--cs-ink-muted)]" />
            <span className="truncate">
              Search
              <span className="sr-only">, open command palette</span>
            </span>
            <KeyCaps keys={[MOD_KEY_LABEL, "K"]} />
          </button>
          {props.action && (
            <a href={safeHref(props.action.href)} className="cs-primary-cta">
              {props.action.label}
            </a>
          )}
          {props.headerExtra}
        </header>
        <main
          id="main"
          ref={mainRef}
          tabIndex={-1}
          className={props.bleed ? "cs-main cs-main-bleed" : "cs-main"}
        >
          <HasSignalContext.Provider value={hasSignal}>
            <HasIqContext.Provider value={Boolean(iq)}>
              <LiveIqContext.Provider value={liveIq}>
                <QuickItemsContext.Provider value={setRegisteredItems}>
                  <NavigateDraft.Provider value={navigateDraft}>
                    {props.children}
                  </NavigateDraft.Provider>
                </QuickItemsContext.Provider>
              </LiveIqContext.Provider>
            </HasIqContext.Provider>
          </HasSignalContext.Provider>
        </main>
      </div>
      <CommandPalette
        open={paletteOpen}
        onClose={closePalette}
        items={paletteItems}
        notice={
          props.paletteNotice ?? (drafts.error ? "Draft notes could not be loaded." : undefined)
        }
        triggerRef={triggerRef}
      />
    </div>
  );
}
