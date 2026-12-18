// Settings, AI (mock settings frames 7, 8 and 9): an alert when AI is off or at its limit,
// optional non-monetary operational status diagnostics (`statusNote`), and a switch per AI part
// showing its delivered state. The switches are disabled in every scene, with the reason in view
// (decision 0006 ruling 21: nothing here calls a model or writes).
import { Alert } from "@/components/alert/Alert";
import type { SignalAi } from "../slice";
import { Toggle } from "../parts/Toggle";
import { Section } from "./Section";

const REASON_ID = "signal-ai-parts-reason";
const INTRO_ON =
  "Opening or refreshing a page never calls a model. These parts do, when a story arrives or a digest is due.";
const INTRO_STOPPED = "Opening or refreshing a page never calls a model.";

/**
 * At the limit the switch of a part that stops still reads as delivered, so the part says it itself.
 * The sentence is the notice's own about digests, quoted from it; where it names none, nothing is added.
 */
function pausedLine(
  state: SignalAi["state"],
  notice: SignalAi["notice"],
  id: string,
): string | null {
  if (state !== "capped" || id !== "digests" || notice === null) return null;
  const sentence = /digests are paused[^.]*/i.exec(notice.text)?.[0];
  return sentence === undefined ? null : `${sentence.charAt(0).toUpperCase()}${sentence.slice(1)}.`;
}

export function AiSection({ ai }: { ai: SignalAi }) {
  const { state, notice, statusNote, parts } = ai;
  return (
    <Section title="AI" hint={state === "on" ? INTRO_ON : INTRO_STOPPED}>
      <div className="flex max-w-[640px] flex-col gap-6">
        {notice === null ? null : (
          <Alert tone={state === "capped" ? "warning" : "info"} title={notice.title}>
            {notice.text}
          </Alert>
        )}
        {statusNote === undefined || statusNote === null || statusNote === "" ? null : (
          <p className="text-small text-text-secondary">{statusNote}</p>
        )}
        {parts.length === 0 ? null : (
          <div className="flex flex-col gap-4">
            <p id={REASON_ID} className="text-small text-text-tertiary">
              The switches show the state of each part. They cannot be changed here.
            </p>
            <ul className="flex flex-col gap-3">
              {parts.map((part) => {
                const paused = pausedLine(state, notice, part.id);
                return (
                  <li key={part.id}>
                    <Toggle
                      label={part.label}
                      hint={part.hint}
                      isSelected={part.on}
                      isDisabled
                      aria-describedby={REASON_ID}
                    />
                    {paused === null ? null : (
                      <p className="mt-1 text-small text-text-secondary">{paused}</p>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </Section>
  );
}
