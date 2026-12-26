import { useResource } from "../connected/useResource";
import { getStarters } from "./apiV2";
import { LIBRARY_UNAVAILABLE } from "./selectionAdapter";
import type { StarterItem } from "./selectionTypes";

export function WelcomeState({
  onSelectStarter,
  onAsk,
  onNote,
}: {
  onSelectStarter: (starter: StarterItem) => void;
  onAsk?: () => void;
  onNote?: () => void;
}) {
  const { value, error, retry } = useResource(getStarters);
  const starters = value?.starters ?? [];
  return (
    <section className="m-auto grid w-full max-w-lg justify-items-center gap-4 py-6 text-center">
      <h2 className="font-display text-h2 font-semibold">What are you researching?</h2>
      {onAsk && (
        <button type="button" className="cs-primary-cta min-h-9" onClick={onAsk}>
          Ask
        </button>
      )}
      {onNote && (
        <button type="button" className="cs-util-btn min-h-9" onClick={onNote}>
          Start a note
        </button>
      )}
      {error ? (
        <p role="alert">
          {LIBRARY_UNAVAILABLE}{" "}
          <button type="button" className="cs-util-btn" onClick={retry}>
            Retry
          </button>
        </p>
      ) : !starters.length ? (
        <p>Ask a question below, or type / for skills and @ for topics.</p>
      ) : (
        <div className="flex flex-wrap justify-center gap-2">
          {starters.map((item) => (
            <button
              key={item.starterHandle}
              type="button"
              className="cs-util-btn min-h-9"
              onClick={() => {
                onSelectStarter(item);
              }}
            >
              {item.text}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
