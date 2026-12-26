import { Button } from "@/components/base/buttons/button";
import { useResource } from "../connected/useResource";
import { getStarters } from "./apiV2";
import { LIBRARY_UNAVAILABLE } from "./selectionAdapter";
import type { StarterItem, StartersReply } from "./selectionTypes";

const NO_STARTERS = (): Promise<StartersReply> => Promise.resolve({ starters: [] });

export function WelcomeState({
  onSelectStarter,
  onAsk,
  onNote,
  loadStarters = true,
}: {
  onSelectStarter: (starter: StarterItem) => void;
  onAsk?: () => void;
  onNote?: () => void;
  loadStarters?: boolean;
}) {
  const { value, error, retry } = useResource(loadStarters ? getStarters : NO_STARTERS);
  const starters = value?.starters ?? [];
  return (
    <section className="m-auto grid w-full max-w-lg justify-items-center gap-4 py-6 text-center">
      <h2 className="font-display text-h2 font-semibold">What are you researching?</h2>
      {(onAsk || onNote) && (
        <div className="flex flex-wrap justify-center gap-2">
          {onAsk && (
            <Button size="sm" color="secondary" className="min-h-9" onPress={onAsk}>
              Ask a question
            </Button>
          )}
          {onNote && (
            <Button size="sm" color="secondary" className="min-h-9" onPress={onNote}>
              Start a note
            </Button>
          )}
        </div>
      )}
      {error ? (
        <p role="alert">
          {LIBRARY_UNAVAILABLE}{" "}
          <button type="button" className="cs-util-btn" onClick={retry}>
            Retry
          </button>
        </p>
      ) : !starters.length ? (
        onAsk ? (
          <p className="text-small text-text-small-strong">Type / for skills or @ for topics.</p>
        ) : (
          <p>Ask a question below, or type / for skills and @ for topics.</p>
        )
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
