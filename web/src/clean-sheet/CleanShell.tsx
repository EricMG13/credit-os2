import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  BarChartSquare02,
  BookOpen01,
  Cube01,
  PlayCircle,
  SearchLg,
  Signal01,
} from "@untitledui/icons";
import type { Area } from "../shell/Shell";
import { CommandPalette, type PaletteDestination } from "./CommandPalette";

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

type Props = {
  current: Area | null;
  bleed?: boolean;
  sections?: readonly { area: Area; href: string; label?: string }[];
  symbol?: string;
  action?: { href: string; label: string };
  account?: ReactNode;
  quickItems?: readonly PaletteDestination[];
  children: ReactNode;
};

/** Clean-sheet light rounded-bento top-bar shell with Cmd/Ctrl+K CommandPalette and density toggle. */
export function CleanShell(props: Props) {
  const mainRef = useRef<HTMLElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [density, setDensity] = useState<"comfortable" | "compact">("comfortable");

  const visibleNav = props.sections
    ? NAV_ITEMS.flatMap((navItem) => {
        const section = props.sections?.find((entry) => entry.area === navItem.area);
        return section
          ? [{ ...navItem, href: section.href, label: section.label ?? navItem.label }]
          : [];
      })
    : NAV_ITEMS.filter((navItem) => navItem.area !== "model");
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
      <header className="cs-topbar">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <div className="inline-flex min-h-9 shrink-0 items-center gap-2.5 px-1">
            <img src={props.symbol ?? "./symbol.svg"} alt="" className="size-6" />
            <span className="whitespace-nowrap text-[15px] font-semibold">Credit OS</span>
          </div>
          <nav aria-label="Areas" className="ml-2 flex min-w-0 items-center">
            <ul className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
              {visibleNav.map(({ area, label, href, icon: Icon }) => (
                <li key={area} className="flex items-center">
                  <a
                    href={href}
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
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <button
            ref={triggerRef}
            type="button"
            onClick={() => {
              setPaletteOpen(true);
            }}
            aria-label="Search, open command palette"
            aria-keyshortcuts="Meta+K Control+K"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            className="cs-util-btn"
          >
            <SearchLg aria-hidden className="size-4 text-[var(--cs-ink-muted)]" />
            <span>Search</span>
            <kbd className="cs-kbd" aria-hidden>
              ⌘K
            </kbd>
          </button>
          <button
            type="button"
            onClick={() => {
              setDensity((prev) => (prev === "comfortable" ? "compact" : "comfortable"));
            }}
            aria-pressed={isCompact}
            aria-label={isCompact ? "Compact density" : "Comfortable density"}
            className="cs-util-btn"
          >
            <span
              className="cs-util-dot size-[7px] rounded-full bg-[var(--cs-ink-muted)]"
              aria-hidden
            />
            <span>{isCompact ? "Compact" : "Comfortable"}</span>
          </button>
          {props.action && (
            <a href={props.action.href} className="cs-primary-cta">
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
        {props.children}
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
