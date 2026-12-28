import type {
  DialogProps as AriaDialogProps,
  ModalOverlayProps as AriaModalOverlayProps,
} from "react-aria-components";
import {
  Dialog as AriaDialog,
  DialogTrigger as AriaDialogTrigger,
  Modal as AriaModal,
  ModalOverlay as AriaModalOverlay,
} from "react-aria-components";
import { cx } from "@/utils/cx";

export const DialogTrigger = AriaDialogTrigger;

export const ModalOverlay = (props: AriaModalOverlayProps) => {
  return (
    <AriaModalOverlay
      {...props}
      className={(state) =>
        cx(
          "fixed inset-0 z-50 flex min-h-dvh w-full items-end justify-center bg-overlay/70 px-4 outline-hidden sm:items-center sm:justify-center sm:px-8",
          // Vertical padding
          "pt-(--modal-pt) pb-(--modal-pb) [--modal-pb:clamp(16px,8vh,64px)] [--modal-pt:16px] sm:[--modal-pb:32px] sm:[--modal-pt:32px]",
          // Animations
          state.isEntering && "duration-200 ease-out animate-in fade-in",
          state.isExiting && "duration-200 ease-in animate-out fade-out",
          typeof props.className === "function" ? props.className(state) : props.className,
        )
      }
    />
  );
};

export const Modal = (props: AriaModalOverlayProps) => (
  <AriaModal
    {...props}
    className={(state) =>
      cx(
        "w-full rounded-ds-lg bg-primary align-middle shadow-2 outline-hidden max-sm:overflow-y-auto",
        // Max height bounded to 85vh and visual viewport so tall dialogs scroll smoothly.
        "max-h-[min(85vh,calc(var(--visual-viewport-height,100vh)-var(--modal-pt)-var(--modal-pb)))] overflow-hidden",
        // Animations
        state.isEntering && "duration-200 ease-out animate-in zoom-in-95",
        state.isExiting && "duration-200 ease-in animate-out zoom-out-95",
        typeof props.className === "function" ? props.className(state) : props.className,
      )
    }
  />
);

export const Dialog = (props: AriaDialogProps) => (
  <AriaDialog
    {...props}
    className={cx(
      "relative max-h-[inherit] w-full overflow-y-auto outline-hidden",
      props.className,
    )}
  />
);
