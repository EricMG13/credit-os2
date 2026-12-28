import { useId } from "react";
import { Button } from "@/components/base/buttons/button";
import { LABEL_WOULD_RISE_NOTICE } from "./refusals";

type Props = {
  busy?: boolean;
  onAcceptPrivate: () => void;
  onStartSeparate: () => void;
};

export function PrivateCard({ busy = false, onAcceptPrivate, onStartSeparate }: Props) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="cs-ops-card flex flex-col gap-3 shadow-none">
      <h2 id={headingId} className="text-h4 font-semibold text-[var(--cs-ink)]">
        Make this chat private?
      </h2>
      <p className="text-body text-[var(--cs-ink)]">{LABEL_WOULD_RISE_NOTICE}</p>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button size="sm" color="secondary" isDisabled={busy} onPress={onStartSeparate}>
          Start a separate chat
        </Button>
        <Button size="sm" isDisabled={busy} onPress={onAcceptPrivate}>
          Turn this chat private
        </Button>
      </div>
    </section>
  );
}
