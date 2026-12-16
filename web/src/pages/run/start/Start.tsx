import { useEffect, useRef } from "react";
import { Heading } from "react-aria-components";
import { Button } from "@/components/base/buttons/button";
import { FeaturedIcon } from "@/components/foundations/featured-icon/featured-icon";
import { Dialog, DialogTrigger, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { StatusShape } from "@/components/status/shapes";
import type { StartDraft } from "../slice";
import { DetailsList } from "./DetailsList";

type Step = Extract<StartDraft, { step: "start" }>;

/** The Start step: the recap before Submit. Submit itself is the step action. */
export function Start({ recap }: Pick<Step, "recap">) {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h2 className="font-display text-h3 text-text-primary">Start</h2>
        <p className="reading-copy text-body text-text-secondary">
          Everything is ready. Review the recap below before starting the run.
        </p>
      </div>
      <DetailsList rows={recap} />
    </div>
  );
}

/** The dialog's own line: this page shows a saved example, so confirming starts nothing. */
const SAVED_EXAMPLE_SUBMIT = "This page shows a saved example: confirming starts no run.";

/** Submit and its one confirmation. Confirming only moves to the started snapshot: nothing is
 *  sent or started, because this page shows saved examples. */
export function Submit({
  confirm,
  blocked,
}: {
  confirm: Step["confirm"];
  blocked?: { id: string };
}) {
  return (
    <SubmitConfirmation
      label="Submit run"
      confirm={{
        title: confirm.title,
        text: "This run stops when it reaches its run limit. Once it starts, what it has spent cannot be taken back.",
        action: "Start run",
      }}
      note={SAVED_EXAMPLE_SUBMIT}
      isDisabled={blocked !== undefined}
      describedBy={blocked?.id}
      onConfirm={() => {
        window.location.hash = `#/run/start/${confirm.started}`;
      }}
    />
  );
}

export function SubmitConfirmation({
  label,
  confirm,
  note,
  isDisabled,
  describedBy,
  className,
  noCost = false,
  facts,
  onConfirm,
}: {
  label: string;
  confirm: Pick<Step["confirm"], "title" | "text" | "action">;
  /** A line after the confirmation text, for a saved-example page. */
  note?: string;
  isDisabled: boolean;
  describedBy?: string;
  className?: string;
  /** A confirmation for a no-cost test: a calm mark, not a warning. */
  noCost?: boolean;
  /** What is being started, restated where it is confirmed. */
  facts?: readonly (readonly [term: string, value: string])[];
  onConfirm: () => void;
}) {
  return (
    <DialogTrigger>
      <Button
        size="xl"
        isDisabled={isDisabled}
        aria-describedby={describedBy}
        className={className}
      >
        {label}
      </Button>
      <ModalOverlay isDismissable>
        <Modal className="max-w-100">
          <Dialog>
            {({ close }) => (
              <div className="flex max-h-[inherit] flex-col">
                <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-6 pb-4">
                  <FeaturedIcon
                    color={noCost ? "brand" : "warning"}
                    size="md"
                    icon={
                      <span className="flex size-4 [&>svg]:size-full">
                        <StatusShape shape={noCost ? "ring" : "triangle"} />
                      </span>
                    }
                  />
                  <div className="flex flex-col gap-1">
                    <Heading slot="title" className="text-h4 text-balance text-text-primary">
                      {confirm.title}
                    </Heading>
                    <p className="reading-copy text-body text-text-secondary tabular-nums">
                      {confirm.text}
                    </p>
                    {note === undefined ? null : (
                      <p className="mt-2 text-sm font-medium text-text-secondary">{note}</p>
                    )}
                  </div>
                  {facts && facts.length > 0 && (
                    <dl className="grid gap-x-4 gap-y-1 rounded-ds-sm bg-surface-subtle p-3 text-small sm:grid-cols-[auto_minmax(0,1fr)]">
                      {facts.map(([term, value]) => (
                        <div key={term} className="contents">
                          <dt className="text-text-tertiary">{term}</dt>
                          <dd className="font-medium wrap-anywhere text-text-primary tabular-nums">
                            {value}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </div>
                <div className="sticky bottom-0 flex flex-col gap-3 border-t border-border-hairline bg-primary px-6 py-4 sm:flex-row">
                  <CancelButton onPress={close} />
                  <Button
                    className="max-[480px]:min-h-11 sm:flex-1"
                    onPress={() => {
                      close();
                      onConfirm();
                    }}
                  >
                    {confirm.action}
                  </Button>
                </div>
              </div>
            )}
          </Dialog>
        </Modal>
      </ModalOverlay>
    </DialogTrigger>
  );
}

/**
 * The dialog's Cancel, which takes the focus when the dialog opens: the default choice is the least
 * destructive action (per the WAI-ARIA alert dialog pattern).
 */
function CancelButton({ onPress }: { onPress: () => void }) {
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <Button
      ref={ref}
      // Focused on opening, whatever opened the dialog: the ring shows for a mouse too.
      className="data-focused:outline-2 data-focused:outline-offset-2 max-[480px]:min-h-11 sm:flex-1"
      color="secondary"
      onPress={onPress}
    >
      Cancel
    </Button>
  );
}
