import { useId, useState } from "react";
import { Clock } from "@untitledui/icons";
import { RadioButton, RadioField, RadioGroup, Text } from "react-aria-components";
import { cx } from "@/utils/cx";
import type { StartDraft } from "../slice";

type Step = Extract<StartDraft, { step: "purpose" }>;
/** A card: the static page passes no duration or eligibility; the connected page supplies both. */
type CardItem = Step["purposes"][number] & {
  eligibility?: string;
  /** "~25 min", "Not yet timed", or "Time varies": how long the pathway usually takes. */
  time?: string;
};

// Kit candidate: radio cards (header strip with title and a check control; body with the
// description and a clean footer of duration and module count).
/** The Purpose step: one card per purpose; the choice lives in memory only. */
export function Purpose({
  chosen,
  purposes,
}: {
  chosen: Step["chosen"];
  purposes: Step["purposes"];
}) {
  const headingId = useId();
  const [selected, setSelected] = useState<string | null>(chosen);
  const savedPurposeCards = purposes.map((purpose) => ({
    ...purpose,
    description: purpose.description.replace(
      /(?:^|\s+)The fullest library, and the most spend\.\s*$/u,
      "",
    ),
  }));
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id={headingId} className="font-display text-h3 text-text-primary">
          Purpose
        </h2>
        <p className="reading-copy text-body text-text-secondary">
          The purpose decides which modules run.
        </p>
      </div>
      <PurposeCards
        label="Purpose"
        value={selected}
        onChange={setSelected}
        purposes={savedPurposeCards}
      />
    </div>
  );
}

export function PurposeCards({
  label,
  value,
  onChange,
  purposes,
  className,
}: {
  label: string;
  value: string | null;
  onChange: (value: string) => void;
  purposes: readonly CardItem[];
  className?: string;
}) {
  return (
    <RadioGroup
      aria-label={label}
      value={value}
      onChange={onChange}
      className={cx("grid grid-cols-1 gap-3", className)}
    >
      {purposes.map((p) => (
        <RadioField key={p.id} value={p.id} aria-label={p.title}>
          <RadioButton
            className={({ isSelected, isFocusVisible }) =>
              cx(
                "flex h-full min-h-8 cursor-pointer flex-col gap-3 rounded-ds-md border bg-surface-card p-4 outline-none",
                isSelected
                  ? "border-action bg-surface-selected"
                  : "border-border-hairline hover:border-border-container",
                isFocusVisible && "outline-2 outline-solid outline-offset-2 outline-focus",
              )
            }
          >
            {({ isSelected }) => (
              <>
                <div className="flex items-center gap-3">
                  <span className="text-h4 font-medium text-text-primary">{p.title}</span>
                  <span
                    aria-hidden="true"
                    className={cx(
                      "ml-auto flex size-4 flex-none items-center justify-center rounded-full border",
                      isSelected ? "border-action" : "border-border-container",
                    )}
                  >
                    {isSelected ? (
                      <svg
                        viewBox="0 0 8 8"
                        data-part="selected-mark"
                        className="size-2 fill-action"
                      >
                        <circle cx="4" cy="4" r="4" />
                      </svg>
                    ) : null}
                  </span>
                </div>
                <Text
                  slot="description"
                  elementType="div"
                  className="flex min-w-0 flex-1 flex-col justify-between gap-3"
                >
                  <p className="text-small text-text-secondary">{p.description}</p>
                  {p.eligibility && (
                    <p className="text-small font-medium text-text-primary">{p.eligibility}</p>
                  )}
                  <span className="flex flex-wrap items-center justify-between gap-2 border-t border-border-hairline pt-3">
                    {p.time ? (
                      <span className="inline-flex items-center gap-1.5 text-small font-medium text-text-small-strong tabular-nums">
                        <Clock
                          aria-hidden="true"
                          className="size-4 shrink-0 text-text-small-strong"
                        />
                        {p.time}
                      </span>
                    ) : null}
                    <span className="text-caption text-text-small-strong tabular-nums">
                      {p.modules}
                    </span>
                  </span>
                </Text>
                {/* Outside the described text so the card's description keeps its own words. */}
                {p.time ? null : (
                  <span className="text-caption text-text-tertiary">Not yet timed</span>
                )}
              </>
            )}
          </RadioButton>
        </RadioField>
      ))}
    </RadioGroup>
  );
}
