import { WelcomeState } from "../WelcomeState";
import type { PickedTopic } from "../workbenchTypes";

export default function AskMode({
  onSelectStarter,
}: {
  onSelectStarter: (prompt: string, topic?: PickedTopic) => void;
}) {
  return <WelcomeState onSelectStarter={onSelectStarter} />;
}
