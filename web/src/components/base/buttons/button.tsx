import type { FC, ReactNode, Ref } from "react";
import { isValidElement } from "react";
import type {
  ButtonProps as AriaButtonProps,
  LinkProps as AriaLinkProps,
} from "react-aria-components";
import { Button as AriaButton, Link as AriaLink } from "react-aria-components";
import { cx, sortCx } from "@/utils/cx";
import type { IconProps } from "@/utils/is-react-component";
import { isReactComponent } from "@/utils/is-react-component";

const SURFACE_DISABLED = [
  "disabled:bg-surface-subtle disabled:text-text-disabled disabled:hover:bg-surface-subtle disabled:data-loading:bg-surface-subtle disabled:hover:text-text-disabled disabled:*:data-icon:text-text-disabled disabled:hover:*:data-icon:text-text-disabled",
  "disabled:before:inset-0 disabled:before:rounded-lg disabled:before:border disabled:before:border-border-subtle disabled:before:mask-none disabled:before:pointer-events-none",
].join(" ");

const LINK_DISABLED =
  "disabled:text-text-disabled disabled:hover:text-text-disabled disabled:*:data-icon:text-text-disabled disabled:hover:*:data-icon:text-text-disabled disabled:hover:*:data-text:decoration-transparent";

export const styles = sortCx({
  common: {
    root: [
      "group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2",
      // Disabled styles
      "disabled:cursor-not-allowed",
      // Same as `icon` but for SSR icons that cannot be passed to the client as functions.
      "*:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all",
    ].join(" "),
    icon: "pointer-events-none size-5 shrink-0 transition-inherit-all",
  },
  sizes: {
    sm: {
      root: "gap-1 rounded-lg px-3 py-2 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2",
      linkRoot: "gap-1 *:data-text:underline-offset-3",
    },
    md: {
      root: "gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5",
      linkRoot: "gap-1 *:data-text:underline-offset-4",
    },
    lg: {
      root: "gap-1.5 rounded-lg px-4 py-2.5 text-md font-semibold before:rounded-[7px] data-icon-only:p-3",
      linkRoot: "gap-1.5 *:data-text:underline-offset-4",
    },
    xl: {
      root: "gap-1.5 rounded-lg px-4.5 py-3 text-md font-semibold before:rounded-[7px] data-icon-only:p-3.5",
      linkRoot: "gap-1.5 *:data-text:underline-offset-4",
    },
  },

  colors: {
    primary: {
      root: [
        "bg-brand-solid text-white hover:bg-brand-solid_hover data-loading:bg-brand-solid_hover",
        // Inner border gradient
        "before:absolute before:inset-px before:border before:border-white/12 before:mask-b-from-0%",
        // Icon styles
        "*:data-icon:text-white/60 hover:*:data-icon:text-white/70",
        SURFACE_DISABLED,
      ].join(" "),
    },
    secondary: {
      root: [
        "bg-primary text-secondary hover:bg-primary_hover hover:text-secondary_hover data-loading:bg-primary_hover",
        // G-18: the 1 px edge is drawn on the before layer, so there is no shadow, ring or layout change.
        "before:inset-0 before:rounded-lg before:border before:border-border-control before:pointer-events-none",
        // Icon styles
        "*:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover",
        SURFACE_DISABLED,
      ].join(" "),
    },
    tertiary: {
      root: [
        "text-tertiary hover:bg-primary_hover hover:text-tertiary_hover data-loading:bg-primary_hover",
        // Icon styles
        "*:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover",
        SURFACE_DISABLED,
      ].join(" "),
    },
    "action-subtle": {
      root: [
        "bg-action-subtle text-pastel-blue-ink hover:bg-action-subtle-hover data-loading:bg-action-subtle-hover",
        // G-18: the 1 px theme-aware edge is drawn on the before layer, so there is no shadow, ring or layout change.
        "before:inset-0 before:rounded-lg before:border before:border-success-edge before:pointer-events-none",
        // Icon styles
        "*:data-icon:text-pastel-blue-ink",
        SURFACE_DISABLED,
      ].join(" "),
    },
    "link-color": {
      root: [
        "justify-normal rounded p-0! text-brand-secondary hover:text-brand-secondary_hover",
        // Inner text underline
        "*:data-text:underline *:data-text:decoration-transparent hover:*:data-text:decoration-fg-brand-secondary_alt",
        // Icon styles
        "*:data-icon:text-fg-brand-secondary_alt hover:*:data-icon:text-fg-brand-secondary_hover",
        LINK_DISABLED,
      ].join(" "),
    },
    "link-gray": {
      root: [
        "justify-normal rounded p-0! text-secondary hover:text-secondary_hover",
        // Inner text underline
        "*:data-text:underline *:data-text:decoration-transparent *:data-text:underline-offset-2 hover:*:data-text:decoration-current",
        // Icon styles
        "*:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover",
        LINK_DISABLED,
      ].join(" "),
    },
    "link-destructive": {
      root: [
        "justify-normal rounded p-0! text-error-primary outline-error hover:text-error-primary_hover",
        // Inner text underline
        "*:data-text:underline *:data-text:decoration-transparent *:data-text:underline-offset-2 hover:*:data-text:decoration-current",
        // Icon styles
        "*:data-icon:text-fg-error-secondary hover:*:data-icon:text-fg-error-primary",
        LINK_DISABLED,
      ].join(" "),
    },
    "primary-destructive": {
      root: [
        "bg-error-solid text-white outline-error hover:bg-error-solid_hover data-loading:bg-error-solid_hover",
        // Inner border gradient
        "before:absolute before:inset-px before:border before:border-white/12 before:mask-b-from-0%",
        // Icon styles
        "*:data-icon:text-white/60 hover:*:data-icon:text-white/70",
        SURFACE_DISABLED,
      ].join(" "),
    },
  },
});

interface CommonProps {
  /** Shows a loading spinner and disables the button (not on a link) */
  isLoading?: boolean;
  /** The size variant of the button */
  size?: keyof typeof styles.sizes;
  /** The color variant of the button */
  color?: keyof typeof styles.colors;
  /** Icon component or element to show before the text */
  iconLeading?: FC<IconProps> | ReactNode;
  /** Icon component or element to show after the text */
  iconTrailing?: FC<IconProps> | ReactNode;
  /** The button label. Omitting it while passing an icon renders a square, icon-only button. */
  children?: ReactNode;
  /** The class name applied to the button. */
  className?: string;
}

export interface ButtonProps
  extends CommonProps, Omit<AriaButtonProps, "children" | "className" | "href"> {
  href?: undefined;
  /** The button element, for code that must focus it. */
  ref?: Ref<HTMLButtonElement>;
}

/** With `href` the button is a link (an anchor) with the same look. */
export interface LinkButtonProps
  extends Omit<CommonProps, "isLoading">, Omit<AriaLinkProps, "children" | "className" | "style"> {
  href: string;
  isLoading?: undefined;
}

function ButtonContents({
  leading,
  trailing,
  children,
  loading,
  link,
}: {
  leading: ButtonProps["iconLeading"];
  trailing: ButtonProps["iconTrailing"];
  children: ReactNode;
  loading: boolean | undefined;
  link: boolean;
}) {
  const Leading = leading;
  const Trailing = trailing;
  return (
    <>
      {isValidElement(Leading) && Leading}
      {isReactComponent(Leading) && <Leading data-icon="leading" className={styles.common.icon} />}
      {loading && <LoadingIcon />}
      {children && (
        <span data-text className={cx("transition-inherit-all", !link && "px-0.5")}>
          {children}
        </span>
      )}
      {isValidElement(Trailing) && Trailing}
      {isReactComponent(Trailing) && (
        <Trailing data-icon="trailing" className={styles.common.icon} />
      )}
    </>
  );
}

function LoadingIcon() {
  return (
    <span
      data-icon="loading"
      aria-hidden="true"
      className={cx(
        styles.common.icon,
        "absolute top-1/2 left-1/2 inline-flex -translate-x-1/2 -translate-y-1/2 animate-spin",
      )}
    >
      <svg fill="none" viewBox="0 0 20 20" aria-hidden="true" className="size-full">
        <circle
          className="stroke-current opacity-30"
          cx="10"
          cy="10"
          r="8"
          fill="none"
          strokeWidth="2"
        />
        <circle
          className="stroke-current"
          cx="10"
          cy="10"
          r="8"
          fill="none"
          strokeWidth="2"
          strokeDasharray="12.5 50"
          strokeLinecap="round"
        />
      </svg>
    </span>
  );
}

function buttonClasses(
  size: keyof typeof styles.sizes,
  color: keyof typeof styles.colors,
  isLinkType: boolean,
  loading: boolean | undefined,
  className: string | undefined,
) {
  return cx(
    styles.common.root,
    styles.sizes[size].root,
    styles.colors[color].root,
    isLinkType && styles.sizes[size].linkRoot,
    loading && "pointer-events-none",
    loading && "[&>*:not([data-icon=loading])]:opacity-0",
    className,
  );
}

export const Button = ({
  size = "md",
  color = "primary",
  children,
  className,
  iconLeading: IconLeading,
  iconTrailing: IconTrailing,
  isLoading: loading,
  ...props
}: ButtonProps | LinkButtonProps) => {
  const isIcon = (IconLeading || IconTrailing) && !children;
  const isLinkType =
    color === "link-color" || color === "link-gray" || color === "link-destructive";

  const classes = buttonClasses(size, color, isLinkType, loading, className);

  if (props.href !== undefined) {
    return (
      <AriaLink
        {...props}
        // A disabled link has no destination: it renders as a span with role link, aria-disabled.
        href={props.isDisabled ? undefined : props.href}
        data-icon-only={isIcon ? true : undefined}
        className={classes}
      >
        <ButtonContents
          leading={IconLeading}
          trailing={IconTrailing}
          children={children}
          loading={loading}
          link={isLinkType}
        />
      </AriaLink>
    );
  }

  return (
    <AriaButton
      data-loading={loading ? true : undefined}
      data-icon-only={isIcon ? true : undefined}
      {...props}
      type={props.type ?? "button"}
      isPending={loading}
      className={classes}
    >
      <ButtonContents
        leading={IconLeading}
        trailing={IconTrailing}
        children={children}
        loading={loading}
        link={isLinkType}
      />
    </AriaButton>
  );
};
