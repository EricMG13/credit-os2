import type { DeltaBadgeProps, DeltaTone } from "@/components/kit/DeltaBadge";

/** A change as the readers hand it over: `changeText` output, the change's sign and its `tone` word. */
type DrawnChange = { text: string; sign: -1 | 0 | 1; tone: DeltaTone };

const WORD: Readonly<Record<DeltaTone, string>> = {
  better: ", better",
  worse: ", worse",
  flat: "",
  none: "",
};

/** The kit badge's props for a change: the sentence is the text in words, then the tone word (none for flat or none). */
export function deltaBadgeProps({ text, sign, tone }: DrawnChange): DeltaBadgeProps {
  const words = text
    .replace(/^[+–−-]/u, "")
    .replace(/\bYoY$/u, "year on year")
    .replace(/\bQoQ$/u, "quarter on quarter")
    .replace(/\bvs (\S.*)$/u, "compared with $1");
  const lead = sign === 0 ? "was unchanged, " : sign === 1 ? "rose " : "fell ";
  return { text, sign, tone, label: `${lead}${words}${WORD[tone]}` };
}
