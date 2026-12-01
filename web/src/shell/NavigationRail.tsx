import { useId, useState, type ReactNode } from "react";
import {
  BarChartSquare02,
  BookOpen01,
  Cube01,
  Pin01,
  PlayCircle,
  Shield01,
  Signal01,
  UserCircle,
} from "@untitledui/icons";
import { Button, Dialog, DialogTrigger, Popover } from "react-aria-components";
import { safeHref } from "../clean-sheet/CommandPalette";
import type { Area } from "./Shell";
import { UTILITY_AREAS } from "./utilityAreas";

const PRIMARY_AREAS = [
  { area: "coverage", label: "Coverage", href: "/coverage", icon: BarChartSquare02 },
  { area: "library", label: "Library", href: "/", icon: BookOpen01 },
  { area: "signal", label: "Signal", href: "/signal", icon: Signal01 },
  { area: "run", label: "Runs", href: "/runs", icon: PlayCircle },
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
    primary: sections ? links(PRIMARY_AREAS) : PRIMARY_AREAS.filter(({ area }) => area !== "model"),
    utilities: links(UTILITY_AREAS),
    admin: links([ADMIN]),
  };
}

function RailLinks({ items, current }: { items: readonly RailLink[]; current: Area | null }) {
  return (
    <ul className="cs-rail-list">
      {items.map(({ area, label, href, icon: Icon }) => (
        <li key={area}>
          <a
            className="cs-rail-item"
            href={safeHref(href)}
            aria-label={label}
            aria-current={area === current ? "page" : undefined}
          >
            <Icon aria-hidden className="size-5 shrink-0" />
            <span className="cs-rail-label">{label}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

function AccountMenu({
  account,
  open,
  setOpen,
  compact,
  toggleDensity,
}: {
  account: ReactNode;
  open: boolean;
  setOpen: (open: boolean) => void;
  compact: boolean;
  toggleDensity: () => void;
}) {
  return (
    <DialogTrigger isOpen={open} onOpenChange={setOpen}>
      <Button className="cs-rail-item" aria-label="Account menu">
        <UserCircle aria-hidden className="size-5 shrink-0" />
        <span className="cs-rail-label">Account menu</span>
      </Button>
      <Popover placement="right bottom" className="cs-account-popover">
        <Dialog aria-label="Account menu" className="grid gap-3 outline-none">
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

export function NavigationRail({
  links,
  current,
  pinned,
  togglePinned,
  compact,
  toggleDensity,
  account,
}: {
  links: ReturnType<typeof railLinks>;
  current: Area | null;
  pinned: boolean;
  togglePinned: () => void;
  compact: boolean;
  toggleDensity: () => void;
  account: ReactNode;
}) {
  const railId = useId();
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const expanded = pinned || hovered || focused || accountOpen;
  return (
    <nav
      aria-label="Areas"
      className="cs-rail"
      data-expanded={expanded}
      onPointerEnter={(event) => {
        if (event.pointerType !== "touch") setHovered(true);
      }}
      onPointerLeave={() => {
        setHovered(false);
      }}
      onFocus={(event) => {
        setFocused(event.target.matches(":focus-visible"));
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
      }}
    >
      <div id={railId} className="cs-rail-content">
        <RailLinks items={links.primary} current={current} />
        <div className="cs-rail-footer">
          <RailLinks items={links.utilities} current={current} />
          <AccountMenu
            account={account}
            open={accountOpen}
            setOpen={setAccountOpen}
            compact={compact}
            toggleDensity={toggleDensity}
          />
          {links.admin.length > 0 && <RailLinks items={links.admin} current={current} />}
          <button
            type="button"
            className="cs-rail-item"
            aria-label="Pin navigation"
            aria-controls={railId}
            aria-expanded={expanded}
            aria-pressed={pinned}
            onClick={togglePinned}
          >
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
