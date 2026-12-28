import { motion } from "motion/react";
import type { ComponentPropsWithRef, ReactNode } from "react";
import { createContext, useContext, useId, useMemo } from "react";
import type {
  TabListProps as AriaTabListProps,
  TabProps as AriaTabProps,
  TabRenderProps as AriaTabRenderProps,
} from "react-aria-components";
import {
  Tab as AriaTab,
  TabList as AriaTabList,
  TabPanel as AriaTabPanel,
  Tabs as AriaTabs,
  TabsContext,
  useSlottedContext,
} from "react-aria-components";
import { Badge } from "@/components/base/badges/badges";
import { SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";

type Orientation = "horizontal" | "vertical";

// Types for different orientations
type HorizontalTypes = "underline";
type VerticalTypes = "line";
type TabTypeColors<T> = T extends "horizontal" ? HorizontalTypes : VerticalTypes;
type TabType = HorizontalTypes | VerticalTypes;

// The Motion marker draws the selected underline. Vertical tabs use their own border.
// Hover changes only the text colour of an unselected tab (D-27).
const getTabStyles = ({ isFocusVisible, isSelected, isHovered }: AriaTabRenderProps) => {
  const state = cx(
    isSelected && "text-brand-secondary",
    isHovered && !isSelected && "text-secondary",
  );
  return {
    underline: cx(
      "relative rounded-none border-b-2 border-b-transparent outline-focus-ring forced-colors:border-b-[Canvas]",
      isFocusVisible && "outline-2 outline-offset-2",
      state,
    ),
    line: cx(
      "rounded-none border-l-2 border-transparent outline-focus-ring",
      isFocusVisible && "outline-2 -outline-offset-2",
      state,
      isSelected && "border-fg-brand-primary_alt",
    ),
  };
};

const sizes = {
  sm: {
    base: "text-sm font-semibold gap-1",
    underline: "px-0.5 pb-2.5 pt-0",
    line: "pl-2.5 pr-3 py-0.5",
  },
  md: {
    base: "text-md font-semibold gap-1.5",
    underline: "px-0.5 pb-2.5 pt-0",
    line: "pr-3.5 pl-3 py-1",
  },
};

// Styles for the tab list of each type
const listStyles = {
  underline: "gap-3",
  line: "gap-2",
};

interface TabListComponentProps<K extends Orientation> extends AriaTabListProps<object> {
  /** The size of the tab list. */
  size?: keyof typeof sizes;
  /** The type of the tab list. */
  type?: TabTypeColors<K>;
  /** The orientation of the tab list. */
  orientation?: K;
}

const TabListContext = createContext<{
  size: keyof typeof sizes;
  type: TabType;
  markerId?: string;
}>({ size: "sm", type: "underline" });

export const TabList = <T extends Orientation>({
  size = "sm",
  type = "underline" as TabTypeColors<T>,
  orientation: orientationProp,
  className,
  children,
  ...otherProps
}: TabListComponentProps<T>) => {
  const context = useSlottedContext(TabsContext);
  const markerId = useId();
  const contextValue = useMemo(() => ({ size, type, markerId }), [size, type, markerId]);

  const orientation = orientationProp ?? context?.orientation ?? "horizontal";

  return (
    <TabListContext.Provider value={contextValue}>
      <AriaTabList
        {...otherProps}
        className={(state) =>
          cx(
            "group flex",

            listStyles[type],

            orientation === "vertical" && "w-max flex-col",

            // Only horizontal tabs with underline type have bottom border
            orientation === "horizontal" &&
              type === "underline" &&
              "relative before:absolute before:inset-x-0 before:bottom-0 before:h-px before:bg-border-secondary",

            typeof className === "function" ? className(state) : className,
          )
        }
      >
        {children}
      </AriaTabList>
    </TabListContext.Provider>
  );
};

export const TabPanel = (props: ComponentPropsWithRef<typeof AriaTabPanel>) => {
  return (
    <AriaTabPanel
      {...props}
      className={(state) =>
        cx(
          "outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2",
          typeof props.className === "function" ? props.className(state) : props.className,
        )
      }
    />
  );
};

interface TabComponentProps extends Omit<AriaTabProps, "children"> {
  /** The label of the tab. */
  children?: ReactNode;
  /** The badge displayed next to the label. */
  badge?: string;
}

export const Tab = ({ children, badge, className, ...otherProps }: TabComponentProps) => {
  const { size, type, markerId } = useContext(TabListContext);

  return (
    <AriaTab
      {...otherProps}
      className={(prop) =>
        cx(
          "z-10 flex h-max cursor-pointer items-center justify-center gap-2 rounded-md whitespace-nowrap text-quaternary transition duration-100 ease-linear",
          "group-orientation-vertical:justify-start",
          sizes[size].base,
          sizes[size][type],
          getTabStyles(prop)[type],
          typeof className === "function" ? className(prop) : className,
        )
      }
    >
      {({ isSelected }) => (
        <>
          <span className={cx("flex items-center gap-1.5", type !== "line" && "px-0.5")}>
            {children}

            {/* Badge */}
            {badge && (
              <Badge
                size="sm"
                color="gray"
                className={cx("hidden transition-inherit-all md:flex", size === "sm" && "-my-px")}
              >
                {badge}
              </Badge>
            )}
          </span>
          {type === "underline" && isSelected && (
            <motion.span
              aria-hidden="true"
              data-motion
              layoutId={markerId}
              layoutDependency={otherProps.id ?? isSelected}
              initial={false}
              transition={SPRING}
              className="pointer-events-none absolute inset-x-0 -bottom-0.5 h-0.5 border-b-2 border-fg-brand-primary_alt forced-colors:border-[Highlight] forced-colors:[forced-color-adjust:none]"
            />
          )}
        </>
      )}
    </AriaTab>
  );
};

export const Tabs = ({ className, ...props }: ComponentPropsWithRef<typeof AriaTabs>) => {
  return (
    <AriaTabs
      keyboardActivation="manual"
      {...props}
      className={(state) =>
        cx("flex w-full flex-col", typeof className === "function" ? className(state) : className)
      }
    />
  );
};
