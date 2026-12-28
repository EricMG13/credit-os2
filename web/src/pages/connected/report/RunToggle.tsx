import { Segmented } from "@/components/kit/Segmented";

export type RunChoice = {
  key: string;
  folder: string;
  href: string;
  label: string;
  accessibleLabel: string;
  pathway: string;
  date: string;
  state: string;
  identity: string;
};

const INLINE_LIMIT = 4;

export function splitRunChoices(choices: readonly RunChoice[], current: string) {
  if (choices.length < 2) return { visible: [], overflow: [] };

  const visible = choices.slice(0, INLINE_LIMIT);
  const olderCurrent = choices.slice(INLINE_LIMIT).find(({ folder }) => folder === current);
  if (olderCurrent) visible[INLINE_LIMIT - 1] = olderCurrent;

  return { visible, overflow: choices.filter((choice) => !visible.includes(choice)) };
}

export function RunToggle({
  choices,
  current,
}: {
  choices: readonly RunChoice[];
  current: string;
}) {
  return (
    <Segmented
      label="Runs of this issuer"
      current={current}
      segments={choices.map(({ folder, href, label, identity, accessibleLabel }) => ({
        key: folder,
        href,
        label: identity ? (
          <span className="grid min-w-0 gap-0.5 py-1 whitespace-normal wrap-anywhere">
            <span>{label}</span>
            <span className="text-caption font-normal text-text-secondary tabular-nums">
              {identity}
            </span>
          </span>
        ) : (
          label
        ),
        accessibleLabel,
      }))}
    />
  );
}
