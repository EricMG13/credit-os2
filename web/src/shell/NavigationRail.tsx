import { useId, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import {
  BarChartSquare02,
  BookOpen01,
  Cube01,
  MessageChatSquare,
  Pin01,
  PlayCircle,
  Shield01,
  Signal01,
  UserCircle,
} from "@untitledui/icons";
import { motion, useReducedMotionConfig } from "motion/react";
import {
  Button,
  Dialog,
  DialogTrigger,
  Popover,
  RadioButton,
  RadioField,
  RadioGroup,
} from "react-aria-components";
import { ENVELOPE } from "@/motion/tokens";
import { safeHref } from "../clean-sheet/CommandPalette";
import type { Area } from "./Shell";
import type { ThemeChoice } from "./theme";
import { UTILITY_AREAS } from "./utilityAreas";

const PRIMARY_AREAS = [
  { area: "coverage", label: "Coverage", href: "/coverage", icon: BarChartSquare02 },
  { area: "library", label: "Library", href: "/", icon: BookOpen01 },
  { area: "signal", label: "Signal", href: "/signal", icon: Signal01 },
  { area: "run", label: "Runs", href: "/runs", icon: PlayCircle },
  { area: "iq", label: "Research Notes", href: "/iq", icon: MessageChatSquare },
  { area: "model", label: "Model", href: "#/model", icon: Cube01 },
] as const;
const ADMIN = { area: "admin", label: "Admin", href: "/admin", icon: Shield01 } as const;

type Section = { area: Area; href: string; label?: string };
type RailLink = {
  area: Area;
  href: string;
  label: string;
  icon: (typeof PRIMARY_AREAS)[number]["icon"];
};

export function railLinks(sections?: readonly Section[]) {
  const links = (items: readonly RailLink[]) =>
    items.flatMap((item) => {
      const section = sections?.find(({ area }) => area === item.area);
      return section ? [{ ...item, ...section, label: section.label ?? item.label }] : [];
    });
  return {
    primary: sections
      ? links(PRIMARY_AREAS)
      : PRIMARY_AREAS.filter(({ area }) => area !== "model" && area !== "iq"),
    utilities: links(UTILITY_AREAS),
    admin: links([ADMIN]),
  };
}

function RailLinks({
  items,
  current,
  highlight,
}: {
  items: readonly RailLink[];
  current: Area | null;
  highlight: (key: string) => ReactNode;
}) {
  return (
    <ul className="cs-rail-list">
      {items.map(({ area, label, href, icon: Icon }) => (
        <li key={area}>
          <a
            className="cs-rail-item"
            data-rail-key={area}
            href={safeHref(href)}
            aria-label={label}
            aria-current={area === current ? "page" : undefined}
          >
            {highlight(area)}
            <Icon aria-hidden className="size-5 shrink-0" />
            <span className="cs-rail-label">{label}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

const THEME_OPTIONS: readonly { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "dim", label: "Dim" },
];

function AccountMenu({
  account,
  open,
  setOpen,
  compact,
  toggleDensity,
  theme,
  setTheme,
  highlight,
}: {
  account: ReactNode;
  open: boolean;
  setOpen: (open: boolean) => void;
  compact: boolean;
  toggleDensity: () => void;
  theme: ThemeChoice;
  setTheme: (theme: ThemeChoice) => void;
  highlight: ReactNode;
}) {
  return (
    <DialogTrigger isOpen={open} onOpenChange={setOpen}>
      <Button className="cs-rail-item" aria-label="Account menu" data-rail-key="account">
        {highlight}
        <UserCircle aria-hidden className="size-5 shrink-0" />
        <span className="cs-rail-label">Account menu</span>
      </Button>
      <Popover placement="right bottom" className="cs-account-popover">
        <Dialog aria-label="Account menu" className="grid gap-3 outline-none">
          <RadioGroup
            aria-label="Theme"
            value={theme}
            onChange={(value) => {
              setTheme(
                THEME_OPTIONS.find(({ value: option }) => option === value)?.value ?? "system",
              );
            }}
            className="grid gap-1"
          >
            <p className="text-small font-semibold" aria-hidden>
              Theme
            </p>
            {THEME_OPTIONS.map(({ value, label }) => (
              <RadioField key={value} value={value} aria-label={label}>
                <RadioButton className="flex min-h-8 accent-[var(--color-action)] [&_input]:outline-none [&>span:first-child]:static! [&>span:first-child]:m-0! [&>span:first-child]:h-auto! [&>span:first-child]:w-auto! [&>span:first-child]:overflow-visible! [&>span:first-child]:[clip-path:none]! [&>span:first-child]:[clip:auto]! cursor-pointer items-center gap-2 rounded-ds-sm px-1 text-small data-[focus-visible]:outline-2 data-[focus-visible]:outline-offset-2 data-[focus-visible]:outline-brand">
                  {label}
                </RadioButton>
              </RadioField>
            ))}
          </RadioGroup>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-small font-semibold">Display density</p>
            <button
              type="button"
              aria-pressed={compact}
              onClick={toggleDensity}
              className="cs-util-btn"
            >
              Compact
            </button>
          </div>
          {account && <div className="cs-rail-account">{account}</div>}
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}

function railItemKey(target: EventTarget, rail: HTMLElement) {
  const item = target instanceof Element ? target.closest<HTMLElement>("[data-rail-key]") : null;
  return item && rail.contains(item) ? item.dataset.railKey : undefined;
}

export function NavigationRail({
  links,
  current,
  pinned,
  togglePinned,
  compact,
  toggleDensity,
  theme,
  setTheme,
  account,
  symbol,
}: {
  links: ReturnType<typeof railLinks>;
  current: Area | null;
  pinned: boolean;
  togglePinned: () => void;
  compact: boolean;
  toggleDensity: () => void;
  theme: ThemeChoice;
  setTheme: (theme: ThemeChoice) => void;
  account: ReactNode;
  symbol: string;
}) {
  const railId = useId();
  const highlightId = useId();
  const reduceMotion = useReducedMotionConfig();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [hoveredKey, setHoveredKey] = useState<string>();
  const [focusedKey, setFocusedKey] = useState<string>();
  const [accountOpen, setAccountOpen] = useState(false);
  const expanded = pinned || hovered || focused || accountOpen;
  const highlightedKey = hoveredKey ?? focusedKey;
  const highlight = (key: string) =>
    highlightedKey === key && (
      <motion.span
        aria-hidden="true"
        data-motion
        className="cs-rail-highlight"
        layoutId={reduceMotion ? undefined : highlightId}
        layoutDependency={highlightedKey}
        initial={false}
        transition={ENVELOPE}
      />
    );

  return (
    <nav
      aria-label="Areas"
      className="cs-rail"
      data-expanded={expanded}
      data-pinned={String(pinned)}
      onPointerEnter={(event) => {
        if (event.pointerType === "touch" || hovered) return;
        // Commit pointer changes before the browser paints the new :hover state.
        flushSync(() => {
          setHovered(true);
        });
      }}
      onPointerOver={(event) => {
        if (event.pointerType === "touch") return;
        const key = railItemKey(event.target, event.currentTarget);
        if (key === hoveredKey) return;
        flushSync(() => {
          setHoveredKey(key);
        });
      }}
      onPointerLeave={() => {
        if (!hovered && hoveredKey === undefined) return;
        flushSync(() => {
          setHovered(false);
          setHoveredKey(undefined);
        });
      }}
      onFocus={(event) => {
        const visible = event.target.matches(":focus-visible");
        setFocused(visible);
        setFocusedKey(visible ? railItemKey(event.target, event.currentTarget) : undefined);
        // Keyboard focus takes over even if the pointer is still resting in the rail.
        if (visible) setHoveredKey(undefined);
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setFocused(false);
          setFocusedKey(undefined);
        }
      }}
    >
      <div id={railId} className="cs-rail-content">
        <a
          className="cs-rail-item cs-rail-logo"
          data-rail-key="home"
          href={safeHref("/coverage")}
          aria-label="Credit OS home"
        >
          {highlight("home")}
          <img src={symbol} alt="" className="size-6 shrink-0" />
          <span className="cs-rail-label">Credit OS</span>
        </a>
        <RailLinks items={links.primary} current={current} highlight={highlight} />
        <div className="cs-rail-footer">
          <RailLinks items={links.utilities} current={current} highlight={highlight} />
          <AccountMenu
            account={account}
            open={accountOpen}
            setOpen={setAccountOpen}
            compact={compact}
            toggleDensity={toggleDensity}
            theme={theme}
            setTheme={setTheme}
            highlight={highlight("account")}
          />
          {links.admin.length > 0 && (
            <RailLinks items={links.admin} current={current} highlight={highlight} />
          )}
          <button
            type="button"
            className="cs-rail-item"
            data-rail-key="pin"
            aria-label="Pin navigation"
            aria-controls={railId}
            aria-expanded={expanded}
            aria-pressed={pinned}
            onClick={togglePinned}
          >
            {highlight("pin")}
            <Pin01 aria-hidden className="size-5 shrink-0" />
            <span className="cs-rail-label">Pin navigation</span>
          </button>
        </div>
      </div>
      <span className="sr-only" role="status">
        {expanded ? "Navigation expanded" : "Navigation collapsed"}
      </span>
    </nav>
  );
}
