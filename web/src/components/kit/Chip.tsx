import { XClose } from "@untitledui/icons";
import {
  AnimatePresence,
  motion,
  MotionConfigContext,
  MotionGlobalConfig,
  useIsPresent,
} from "motion/react";
import {
  Component,
  useContext,
  useRef,
  useState,
  type ReactNode,
  type Ref,
  type RefObject,
} from "react";
import { mountInitial } from "@/motion/mountInitial";
import { ENVELOPE, SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";

const CHIP =
  "inline-flex min-h-8 max-w-full items-center rounded-ds-xs border px-3 py-1 text-left text-small font-medium break-words outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11 max-[480px]:min-w-11 max-[480px]:justify-center cursor-pointer";
const CHIP_TRANSITION = "transition duration-100 ease-linear";
const ON = "border-action-subtle-hover bg-surface-selected text-text-link";
const OFF =
  "border-border-hairline bg-surface-card text-text-secondary hover:border-border-container hover:text-text-primary";

/** One filter chip: a toggle button; the pressed chip carries the accent tint. */
export function Chip({
  pressed,
  onPress,
  children,
  label,
}: {
  pressed: boolean;
  onPress: () => void;
  children: string;
  /** An accessible name where the visible text is not enough. */
  label?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={label}
      className={cx(CHIP, CHIP_TRANSITION, pressed ? ON : OFF)}
      onClick={onPress}
    >
      {children}
    </button>
  );
}

/**
 * A labelled group of chips over a list of choices plus All. A chosen value the list no longer
 * holds stays on screen as "(unavailable)" so a copied address never hides its own filter.
 */
export function ChipGroup({
  label,
  choices,
  value,
  onChange,
  all = "All",
}: {
  label: string;
  choices: readonly string[];
  value: string;
  onChange: (value: string) => void;
  all?: string;
}) {
  const missing = value !== "all" && !choices.includes(value);
  return (
    <div role="group" aria-label={label} className="flex min-w-0 flex-wrap items-center gap-2">
      <span aria-hidden="true" className="text-caption text-text-tertiary">
        {label}
      </span>
      <Chip
        pressed={value === "all"}
        onPress={() => {
          onChange("all");
        }}
      >
        {all}
      </Chip>
      {missing && (
        <Chip
          pressed
          onPress={() => {
            onChange("all");
          }}
        >
          {`${value} (unavailable)`}
        </Chip>
      )}
      {choices.map((choice) => (
        <Chip
          key={choice}
          pressed={value === choice}
          onPress={() => {
            onChange(value === choice ? "all" : choice);
          }}
        >
          {choice}
        </Chip>
      ))}
    </div>
  );
}

/** A chip that stands for a filter in force and removes it when pressed. */
export function RemovableChip({
  onRemove,
  children,
  ref,
  leaving = false,
  entityClassName,
  removalGroup,
}: {
  onRemove: () => void;
  children: string;
  ref?: Ref<HTMLButtonElement>;
  leaving?: boolean;
  entityClassName?: string;
  removalGroup?: string;
}) {
  return (
    <button
      ref={ref}
      type="button"
      data-removable-chip
      data-removal-group={removalGroup}
      aria-label={`${entityClassName ? "Remove" : "Remove filter"} ${children}`}
      title={entityClassName ? undefined : children}
      disabled={leaving}
      className={entityClassName ?? cx(CHIP, ON, "gap-1.5")}
      onClick={onRemove}
    >
      {entityClassName ? (
        `${children} ×`
      ) : (
        <>
          <span className="min-w-0">{children}</span>
          <XClose aria-hidden className="size-3.5 flex-none" />
        </>
      )}
    </button>
  );
}

type SlotProps = {
  present: boolean;
  element: RefObject<HTMLSpanElement | null>;
  children: ReactNode;
};

/** Move a leaving chip out of flex flow in the same commit, using CSSOM under the CSP. */
class HoldExitPosition extends Component<SlotProps> {
  getSnapshotBeforeUpdate(previous: SlotProps) {
    const node = this.props.element.current;
    if (!node || !previous.present || this.props.present) return null;
    return { top: node.offsetTop, left: node.offsetLeft, width: node.offsetWidth };
  }

  componentDidUpdate(
    previous: SlotProps,
    _state: unknown,
    position: { top: number; left: number; width: number } | null,
  ) {
    const node = this.props.element.current;
    if (!node) return;
    if (position) {
      node.style.top = `${String(position.top)}px`;
      node.style.left = `${String(position.left)}px`;
      node.style.width = `${String(position.width)}px`;
    } else if (!previous.present && this.props.present) {
      node.style.removeProperty("top");
      node.style.removeProperty("left");
      node.style.removeProperty("width");
    }
  }

  render() {
    return this.props.children;
  }
}

type RailHeightProps = {
  active: boolean;
  holding: boolean;
  element: RefObject<HTMLDivElement | null>;
  children: ReactNode;
};

/** Keep a rail's in-flow height while its last chip exits in `position: absolute`. */
class HoldRailHeight extends Component<RailHeightProps> {
  getSnapshotBeforeUpdate(previous: RailHeightProps) {
    const node = this.props.element.current;
    if (!node || !previous.active || this.props.active || !this.props.holding) return null;
    return node.offsetHeight;
  }

  componentDidUpdate(_previous: RailHeightProps, _state: unknown, height: number | null) {
    const node = this.props.element.current;
    if (!node) return;
    if (this.props.holding && height !== null && height > 0) {
      node.style.minHeight = `${String(height)}px`;
    } else if (!this.props.holding) {
      node.style.removeProperty("min-height");
    }
  }

  render() {
    return this.props.children;
  }
}

export type RemovableChipItem = {
  key: string;
  label: string;
  onRemove?: () => void;
  removalGroup?: string;
};

function RailChip({
  item,
  entityClassName,
  remove,
}: {
  item: RemovableChipItem;
  entityClassName?: string;
  remove: (button: HTMLButtonElement | null, onRemove: () => void) => void;
}) {
  const present = useIsPresent();
  const element = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  if (instant && !present) return null;
  const { label, onRemove } = item;
  return (
    <HoldExitPosition present={present} element={element}>
      <motion.span
        ref={element}
        data-motion={present ? "" : "leaving"}
        inert={!present}
        aria-hidden={!present || undefined}
        className={cx("flex min-w-0 max-w-full", !present && "pointer-events-none absolute")}
        layout={instant ? false : "position"}
        initial={mountInitial(instant ? false : { opacity: 0 })}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0, transition: ENVELOPE }}
        transition={{ opacity: ENVELOPE, layout: SPRING }}
      >
        {onRemove ? (
          <RemovableChip
            ref={button}
            entityClassName={entityClassName}
            removalGroup={item.removalGroup}
            leaving={!present}
            onRemove={() => {
              remove(button.current, onRemove);
            }}
          >
            {label}
          </RemovableChip>
        ) : (
          label
        )}
      </motion.span>
    </HoldExitPosition>
  );
}

/** A mounted rail can retain its last chip during exit without retaining its group role. */
export function RemovableChips({
  items,
  focusFallback,
  label,
  className,
  entityClassName,
  action,
}: {
  items: readonly RemovableChipItem[];
  focusFallback: () => HTMLElement | null;
  label?: string;
  className?: string | ((hasVisibleChips: boolean) => string);
  entityClassName?: string;
  action?: ReactNode;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  const [exiting, setExiting] = useState(false);
  const [prevCount, setPrevCount] = useState(items.length);
  if (items.length !== prevCount) {
    setPrevCount(items.length);
    if (!instant && prevCount > 0 && items.length === 0) {
      setExiting(true);
    } else if (items.length > 0 && exiting) {
      setExiting(false);
    }
  }
  if (instant && exiting) {
    setExiting(false);
  }
  const holding = !instant && exiting && items.length === 0;
  const hasVisibleChips = items.length > 0 || holding;
  const resolvedClassName =
    typeof className === "function" ? className(hasVisibleChips) : className;
  const remove = (button: HTMLButtonElement | null, onRemove: () => void) => {
    if (button && button.ownerDocument.activeElement === button) {
      const buttons = Array.from(
        rail.current?.querySelectorAll<HTMLButtonElement>("button[data-removable-chip]:enabled") ??
          [],
      );
      const index = buttons.indexOf(button);
      const group = button.dataset.removalGroup;
      const remains = (candidate: HTMLButtonElement) =>
        !group || candidate.dataset.removalGroup !== group;
      const next = buttons.slice(index + 1).find(remains);
      const previous = buttons.slice(0, index).reverse().find(remains);
      (next ?? previous ?? focusFallback())?.focus();
    }
    onRemove();
  };
  return (
    <HoldRailHeight active={items.length > 0} holding={holding} element={rail}>
      <div
        ref={rail}
        role={label && items.length ? "group" : undefined}
        aria-label={items.length ? label : undefined}
        className={cx("flex flex-wrap", resolvedClassName)}
      >
        <AnimatePresence
          initial={false}
          onExitComplete={() => {
            setExiting(false);
          }}
        >
          {items.map((item) => (
            <RailChip
              key={item.key}
              item={item}
              entityClassName={entityClassName}
              remove={remove}
            />
          ))}
        </AnimatePresence>
        {items.length > 0 && action && (
          <motion.span
            data-motion
            layout={instant ? false : "position"}
            initial={false}
            transition={SPRING}
          >
            {action}
          </motion.span>
        )}
      </div>
    </HoldRailHeight>
  );
}
