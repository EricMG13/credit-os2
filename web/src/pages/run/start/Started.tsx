import { useEffect, useRef } from "react";
import { Alert } from "@/components/alert/Alert";
import { TextLink } from "../TextLink";
import { type StartDraft, withoutRunPricing } from "../slice";

type Step = Extract<StartDraft, { step: "started" }>;

/** Focus the alert's title on mount so a screen reader announces it and Tab reaches its links. */
export function Started({ issuer, draft }: { issuer: string; draft: Step }) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const title = panel.current?.querySelector("strong");
    if (title == null) return;
    title.tabIndex = -1;
    title.focus();
  }, []);
  return (
    <div ref={panel} className="flex flex-col gap-4">
      <Alert
        tone="info"
        title={draft.title}
        action={
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap gap-3">
              <TextLink href={`#/run/activity/${draft.activity}`}>Watch run activity</TextLink>
              <TextLink href="#/" grey>
                Back to the library
              </TextLink>
            </div>
          </div>
        }
      >
        {withoutRunPricing(draft.text)}
        <span className="mt-1 block">This page shows a saved example, so no run was started.</span>
      </Alert>
      <p className="text-sm text-text-tertiary">
        In a live run you can close this page: the run carries on, and its library appears under{" "}
        {issuer} when it finishes.
      </p>
    </div>
  );
}
