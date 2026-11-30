import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import {
  AlignJustify,
  BarChartSquare02,
  BookOpen01,
  Cube01,
  PlayCircle,
  SearchLg,
  Signal01,
} from "@untitledui/icons";
import { UTILITY_AREAS } from "../shell/utilityAreas";
import type { Shell } from "../shell/Shell";
import { CommandPalette, safeHref, type PaletteDestination } from "./CommandPalette";

const DENSITY_KEY = "credit-os:density";

function readSavedDensity(): "comfortable" | "compact" {
  try {
    return window.localStorage.getItem(DENSITY_KEY) === "compact" ? "compact" : "comfortable";
  } catch (error) {
    // Fail open to comfortable density when storage is blocked or throws in restricted environments.
    console.warn("Could not access localStorage for density preference", error);
    return "comfortable";
  }
}

function writeSavedDensity(value: "comfortable" | "compact") {
  try {
    window.localStorage.setItem(DENSITY_KEY, value);
  } catch (error) {
    // Fail open if storage quota or privacy mode rejects writes; keep in-memory toggle working.
    console.warn("Could not access localStorage for density preference", error);
  }
}

const QuickItemsContext = createContext<((items: readonly PaletteDestination[]) => void) | null>(
  null,
);

const HasSignalContext = createContext(false);

/** Whether the hosting CleanShell lists Signal in its top-bar navigation (`area === "signal"`). */
export function useHasSignal(): boolean {
  return useContext(HasSignalContext);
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

const NAV_ITEMS = [
  { area: "library", label: "Library", href: "/", icon: BookOpen01 },
  { area: "coverage", label: "Coverage", href: "/coverage", icon: BarChartSquare02 },
  { area: "model", label: "Model", href: "#/model", icon: Cube01 },
  { area: "run", label: "Run activity", href: "/runs", icon: PlayCircle },
  { area: "signal", label: "Signal", href: "/signal", icon: Signal01 },
] as const;

const isPaletteShortcut = (event: globalThis.KeyboardEvent) => {
  if (event.repeat || event.altKey || event.shiftKey) return false;
  if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k") return false;
  const target = event.target;
  if (!event.ctrlKey || event.metaKey || !(target instanceof HTMLElement)) return true;
  if (target.closest(".cs-dialog")) return true;
  return !(target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
};

type Props = ComponentProps<typeof Shell> & {
  quickItems?: readonly PaletteDestination[];
  headerExtra?: ReactNode;
};

/** Clean-sheet light rounded-bento top-bar shell with Cmd/Ctrl+K CommandPalette and density toggle. */
export function CleanShell(props: Props) {
  const mainRef = useRef<HTMLElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [density, setDensity] = useState<"comfortable" | "compact">(readSavedDensity);
  const [registeredItems, setRegisteredItems] = useState<readonly PaletteDestination[]>([]);

  const visibleNav = props.sections
    ? [...NAV_ITEMS, ...UTILITY_AREAS].flatMap((navItem) => {
        const section = props.sections?.find((entry) => entry.area === navItem.area);
        return section
          ? [{ ...navItem, href: section.href, label: section.label ?? navItem.label }]
          : [];
      })
    : NAV_ITEMS.filter((navItem) => navItem.area !== "model");
  const hasSignal = Boolean(props.sections?.some((entry) => entry.area === "signal"));
  const paletteItems: PaletteDestination[] = [
    ...visibleNav.map((navItem) => ({
      id: `nav-${navItem.area}`,
      label: navItem.label,
      href: navItem.href,
      group: "Destinations" as const,
    })),
    ...(props.action
      ? [
          {
            id: "action-start-run",
            ...props.action,
            group: "Actions" as const,
            detail: "Prepare and submit a run",
          },
        ]
      : []),
    ...(props.quickItems ?? []),
    ...registeredItems,
  ];

  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (isPaletteShortcut(event)) {
        event.preventDefault();
        setPaletteOpen((prevOpen) => !prevOpen);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const closePalette = useCallback(() => {
    setPaletteOpen(false);
  }, []);

  const isCompact = density === "compact";
  return (
    <div className="cs-root" data-density={density}>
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
      <header className="cs-topbar max-sm:px-2!">
        <div className="flex min-w-0 flex-1 items-center gap-2.5 max-xl:contents">
          <div className="inline-flex min-h-9 shrink-0 items-center gap-2.5 px-1">
            <img src={props.symbol ?? "./symbol.svg"} alt="" className="size-6" />
            <span className="whitespace-nowrap text-[15px] font-semibold max-sm:sr-only">
              Credit OS
            </span>
          </div>
          <nav
            aria-label="Areas"
            className="ml-2 flex min-w-0 items-center max-xl:order-last max-xl:basis-full max-xl:ml-0"
          >
            <ul className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
              {visibleNav.map(({ area, label, href, icon: Icon }) => (
                <li key={area} className="flex items-center">
                  <a
                    href={safeHref(href)}
                    aria-current={area === props.current ? "page" : undefined}
                    className={`cs-nav-link${area === props.current ? " is-active" : ""}`}
                  >
                    <Icon aria-hidden className="size-4 shrink-0" />
                    <span>{label}</span>
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </div>
        <div className="flex min-w-0 flex-wrap items-center justify-end gap-2.5 max-sm:gap-1">
          <button
            ref={triggerRef}
            type="button"
            onClick={() => {
              setPaletteOpen(true);
            }}
            title="Quick jump"
            aria-keyshortcuts="Meta+K Control+K"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            className="cs-util-btn max-sm:justify-center max-sm:px-2!"
          >
            <SearchLg aria-hidden className="size-4 text-[var(--cs-ink-muted)]" />
            <span className="max-sm:sr-only">
              Quick jump<span className="sr-only">, open command palette</span>
            </span>
            <kbd className="cs-kbd max-sm:hidden!" aria-hidden="true">
              ⌘K
            </kbd>
          </button>
          <button
            type="button"
            onClick={() => {
              setDensity((prev) => {
                const next = prev === "comfortable" ? "compact" : "comfortable";
                writeSavedDensity(next);
                return next;
              });
            }}
            title="Compact layout"
            aria-pressed={isCompact}
            className="cs-util-btn max-sm:justify-center max-sm:px-2!"
          >
            <AlignJustify
              aria-hidden
              className={`size-4 shrink-0 ${isCompact ? "text-[var(--cs-accent)]" : "text-[var(--cs-ink-muted)]"}`}
            />
            <span className="max-sm:sr-only">Compact</span>
          </button>
          {props.headerExtra}
          {props.action && (
            <a href={safeHref(props.action.href)} className="cs-primary-cta max-sm:px-2.5!">
              {props.action.label}
            </a>
          )}
          {props.account}
        </div>
      </header>
      <main
        id="main"
        ref={mainRef}
        tabIndex={-1}
        className={props.bleed ? "cs-main cs-main-bleed" : "cs-main"}
      >
        <HasSignalContext.Provider value={hasSignal}>
          <QuickItemsContext.Provider value={setRegisteredItems}>
            {props.children}
          </QuickItemsContext.Provider>
        </HasSignalContext.Provider>
      </main>
      <CommandPalette
        open={paletteOpen}
        onClose={closePalette}
        items={paletteItems}
        triggerRef={triggerRef}
      />
    </div>
  );
}
