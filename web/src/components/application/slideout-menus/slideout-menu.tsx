import {
  useCallback,
  useContext,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentPropsWithRef,
  type ReactNode,
  type Ref,
  type RefAttributes,
} from "react";
import type {
  DialogProps as AriaDialogProps,
  ModalOverlayProps as AriaModalOverlayProps,
  ModalRenderProps as AriaModalRenderProps,
} from "react-aria-components";
import {
  Dialog as AriaDialog,
  DialogTrigger as AriaDialogTrigger,
  Modal as AriaModal,
  ModalOverlay as AriaModalOverlay,
  OverlayTriggerStateContext,
} from "react-aria-components";
import { CloseButton } from "@/components/base/buttons/close-button";
import { cx } from "@/utils/cx";

/** The edge of the window the panel is fixed to and slides from. */
type Side = "left" | "right";

interface ModalOverlayProps extends AriaModalOverlayProps, RefAttributes<HTMLDivElement> {
  side: Side;
}

function assignRef<T>(ref: Ref<T> | undefined, value: T | null) {
  if (typeof ref === "function") ref(value);
  else if (ref) ref.current = value;
}

/**
 * True once the exit animation of a leaving drawer is cancelled (the animation is named `exit`
 * by tailwindcss-animate). The print rule hides a leaving
 * element with `display: none`, which cancels its animations; React Aria waits on them and
 * swallows the cancellation, so it would never remove the drawer. The drawer is gone from the
 * printed page already, so it is dropped when the cancellation arrives.
 */
function useExitCancelled(leaving: boolean) {
  const [node, setNode] = useState<HTMLElement | null>(null);
  const [cancelled, setCancelled] = useState(false);
  useLayoutEffect(() => {
    if (!leaving || !node) return;
    // jsdom has no animations; there the exit ends at once and nothing can be cancelled.
    if (typeof node.getAnimations !== "function") return;
    const onCancel = () => {
      setCancelled(true);
    };
    // Only the exit animation: closing during the enter animation cancels that one, and the
    // exit that follows must still play.
    const exits = node
      .getAnimations()
      .filter((animation) => "animationName" in animation && animation.animationName === "exit");
    for (const animation of exits) animation.addEventListener("cancel", onCancel);
    return () => {
      for (const animation of exits) animation.removeEventListener("cancel", onCancel);
      // A reopened drawer starts its next exit afresh.
      setCancelled(false);
    };
  }, [leaving, node]);
  return { setNode, dropped: leaving && cancelled };
}

const ModalOverlay = ({ side, ...props }: ModalOverlayProps) => {
  const triggerState = useContext(OverlayTriggerStateContext);
  const isOpen = props.isOpen ?? triggerState?.isOpen;
  const { setNode, dropped } = useExitCancelled(isOpen === false);
  const forwardedRef = props.ref;
  const setRef = useCallback(
    (node: HTMLDivElement | null) => {
      setNode(node);
      assignRef(forwardedRef, node);
    },
    [setNode, forwardedRef],
  );
  if (dropped) return null;
  return (
    <AriaModalOverlay
      {...props}
      ref={setRef}
      data-motion={isOpen === false ? "leaving" : ""}
      className={(state) =>
        cx(
          "fixed inset-0 z-50 flex min-h-dvh w-full items-center bg-overlay/70 outline-hidden ease-[cubic-bezier(.2,0,0,1)]",
          // The strip of overlay left on the side away from the panel.
          side === "left" ? "justify-start pr-6 md:pr-10" : "justify-end pl-6 md:pl-10",
          state.isEntering && !state.isExiting && "duration-200 animate-in fade-in",
          state.isExiting && "duration-200 animate-out fade-out",
          typeof props.className === "function" ? props.className(state) : props.className,
        )
      }
    />
  );
};
ModalOverlay.displayName = "ModalOverlay";

interface ModalProps extends AriaModalOverlayProps, RefAttributes<HTMLDivElement> {
  side: Side;
}

const Modal = ({ side, ...props }: ModalProps) => (
  <AriaModal
    {...props}
    className={(state) =>
      cx(
        "inset-y-0 h-full w-full max-w-100 shadow-xl transition ease-[cubic-bezier(.2,0,0,1)]",
        side === "left" ? "left-0" : "right-0",
        state.isEntering &&
          !state.isExiting &&
          cx(
            "duration-200 animate-in",
            side === "left" ? "slide-in-from-left" : "slide-in-from-right",
          ),
        state.isExiting &&
          cx(
            "duration-200 animate-out",
            side === "left" ? "slide-out-to-left" : "slide-out-to-right",
          ),
        typeof props.className === "function" ? props.className(state) : props.className,
      )
    }
  />
);
Modal.displayName = "Modal";

/** Retain the last open content until React Aria removes the departing portal. */
export function useDrawerSnapshot<T>(current: T | null) {
  const [retained, setRetained] = useState(() => current);
  if (current !== null && current !== retained) setRetained(() => current);
  const clear = () => {
    setRetained(null);
  };
  return { snapshot: current ?? retained, clear };
}

const outsideOpener = (active: Element | null, dialog: HTMLElement | null) =>
  active instanceof HTMLElement && active !== document.body && !dialog?.contains(active)
    ? active
    : null;

function Lifecycle({ open, onDismissed }: { open: boolean; onDismissed?: () => void }) {
  const anchorRef = useRef<HTMLSpanElement>(null);
  const refs = useRef<{
    dialog: HTMLElement | null;
    initial: HTMLElement | null;
    reopened: HTMLElement | null;
    open: boolean;
  }>({ dialog: null, initial: null, reopened: null, open });
  const prevLayout = useRef(open);
  const prevEffect = useRef(false);
  const dismiss = useEffectEvent(() => {
    if (open) return;
    onDismissed?.();
    const { dialog, initial, reopened: target } = refs.current;
    if (!target) return;
    requestAnimationFrame(() => {
      const active = document.activeElement;
      if (
        !dialog?.isConnected &&
        target.isConnected &&
        !target.closest('[inert], [aria-hidden="true"]') &&
        (!active || active === document.body || active === initial)
      )
        target.focus({ preventScroll: true });
    });
  });
  useLayoutEffect(() => {
    const dialog = anchorRef.current?.closest<HTMLElement>('[role="dialog"]') ?? null;
    refs.current.dialog = dialog;
    refs.current.initial = outsideOpener(document.activeElement, dialog);
    return dismiss;
  }, []);
  useLayoutEffect(() => {
    refs.current.open = open;
    if (!prevLayout.current && open)
      refs.current.reopened =
        outsideOpener(document.activeElement, refs.current.dialog) ?? refs.current.reopened;
    prevLayout.current = open;
  }, [open]);
  useEffect(() => {
    const dialog = refs.current.dialog;
    if (!prevEffect.current && open && dialog && !dialog.contains(document.activeElement))
      dialog.focus({ preventScroll: true });
    prevEffect.current = open;
    if (!open || !dialog) return;
    const keepFocus = (e: FocusEvent) => {
      if (e.relatedTarget instanceof Node && dialog.contains(e.relatedTarget)) return;
      queueMicrotask(() => {
        const hidden = dialog.closest('[data-exiting], [inert], [aria-hidden="true"]');
        const active = document.activeElement;
        const stay = refs.current.open && dialog.isConnected && !hidden;
        if (stay && (!active || active === document.body)) dialog.focus({ preventScroll: true });
      });
    };
    dialog.addEventListener("focusout", keepFocus);
    return () => {
      dialog.removeEventListener("focusout", keepFocus);
    };
  }, [open]);
  return <span ref={anchorRef} hidden aria-hidden="true" />;
}

interface DialogProps extends AriaDialogProps, RefAttributes<HTMLElement> {}

const Dialog = ({ "aria-label": ariaLabel, ...props }: DialogProps) => (
  <AriaDialog
    role="dialog"
    aria-label={ariaLabel ?? (props["aria-labelledby"] === undefined ? "Slideout menu" : undefined)}
    {...props}
    className={cx(
      "relative flex size-full flex-col items-start gap-6 overflow-y-auto bg-primary ring-1 ring-secondary_alt outline-hidden",
      props.className,
    )}
  />
);
Dialog.displayName = "Dialog";

interface SlideoutMenuProps
  extends Omit<AriaModalOverlayProps, "children">, RefAttributes<HTMLDivElement> {
  /** The content of the menu. Can be a render prop that receives the modal state along with a `close` function. */
  children: ReactNode | ((children: AriaModalRenderProps & { close: () => void }) => ReactNode);
  /** Which edge the panel opens from; the right unless said. */
  side?: Side;
  /** The class name applied to the inner dialog, while `className` styles the sliding panel. */
  dialogClassName?: string;
  dialogRef?: RefAttributes<HTMLElement>["ref"];
  /** Called when React Aria removes the closed dialog after its exit. */
  onDismissed?: () => void;
  /** Extra classes applied to the modal backdrop overlay. */
  overlayClassName?: string;
  /** The dialog's accessible name, as a string or the id of the element that holds it. */
  "aria-label"?: string;
  "aria-labelledby"?: string;
}

const Menu = ({
  children,
  dialogClassName,
  dialogRef,
  onDismissed,
  overlayClassName,
  side = "right",
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledby,
  ...props
}: SlideoutMenuProps) => {
  return (
    <ModalOverlay
      side={side}
      {...props}
      className={(state) =>
        cx(
          typeof props.className === "function" ? props.className(state) : props.className,
          overlayClassName,
        )
      }
    >
      <Modal
        side={side}
        className={(state) =>
          cx(typeof props.className === "function" ? props.className(state) : props.className)
        }
      >
        {(state) => (
          <Dialog
            ref={dialogRef}
            className={dialogClassName}
            aria-label={ariaLabel}
            aria-labelledby={ariaLabelledby}
          >
            {({ close }) => (
              <>
                {typeof children === "function" ? children({ ...state, close }) : children}
                <Lifecycle open={state.state.isOpen} onDismissed={onDismissed} />
              </>
            )}
          </Dialog>
        )}
      </Modal>
    </ModalOverlay>
  );
};
Menu.displayName = "SlideoutMenu";

const Content = (props: ComponentPropsWithRef<"div">) => {
  return (
    <div
      {...props}
      className={cx(
        "flex size-full flex-col gap-6 overflow-y-auto overscroll-auto px-4 md:px-6",
        props.className,
      )}
    />
  );
};
Content.displayName = "SlideoutContent";

interface SlideoutHeaderProps extends ComponentPropsWithRef<"header"> {
  /** Handler called when the close button in the top right corner is pressed. */
  onClose?: () => void;
  /** Extra classes applied to the close button in the top right corner. */
  closeClassName?: string;
}

const Header = ({
  className,
  children,
  onClose,
  closeClassName,
  ...props
}: SlideoutHeaderProps) => {
  return (
    <header {...props} className={cx("relative z-1 w-full px-4 pt-6 md:px-6", className)}>
      {children}
      <CloseButton
        className={cx(
          "absolute top-3 right-3 shrink-0 focus-visible:outline-solid",
          closeClassName,
        )}
        onPress={onClose}
      />
    </header>
  );
};
Header.displayName = "SlideoutHeader";

const Footer = (props: ComponentPropsWithRef<"footer">) => {
  return (
    <footer
      {...props}
      className={cx(
        "w-full p-4 shadow-[inset_0px_1px_0px_0px] shadow-border-hairline md:px-6",
        props.className,
      )}
    />
  );
};
Footer.displayName = "SlideoutFooter";

const SlideoutMenu = Menu as typeof Menu & {
  Trigger: typeof AriaDialogTrigger;
  Content: typeof Content;
  Header: typeof Header;
  Footer: typeof Footer;
};
SlideoutMenu.displayName = "SlideoutMenu";

SlideoutMenu.Trigger = AriaDialogTrigger;
SlideoutMenu.Content = Content;
SlideoutMenu.Header = Header;
SlideoutMenu.Footer = Footer;

export { SlideoutMenu };
