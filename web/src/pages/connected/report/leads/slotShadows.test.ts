import { expect, it } from "vitest";
import { ForwardLead } from "./cp2g";
import { FORWARD_SLOTS_FOR_GAPS } from "./cp2gSlots";
import { SecurityLead } from "./cp3";
import { SECURITY_SLOTS_FOR_GAPS } from "./cp3Slots";
import { leadProps, markdownHandoff } from "./lead.fixture";
import type { ModuleSlot } from "./types";

const BLOCKED = "## Findings\n### Bottom line\nNot assessable: missing inputs.";
const READABLE = "## Findings\n### Bottom line\nNeutral.\n";

// The shadow lists feed Evidence > What's missing without importing the lead; they are pinned to
// the real slots here so a change to one cannot silently drop or add a "not in this run" row.
it.each([
  ["CP-2G", ForwardLead.slots, FORWARD_SLOTS_FOR_GAPS],
  ["CP-3", SecurityLead.slots, SECURITY_SLOTS_FOR_GAPS],
] as const)(
  "%s shadow slots match the real slots",
  (module, real, shadow: readonly ModuleSlot[]) => {
    const describe = (slots: readonly ModuleSlot[] | undefined) =>
      (slots ?? []).map(({ id, size, label, title }) => ({ id, size, label, title }));
    expect(describe(shadow)).toEqual(describe(real));
    for (const text of [BLOCKED, READABLE]) {
      const props = leadProps(markdownHandoff(module, text));
      const presence = (slots: readonly ModuleSlot[] | undefined) =>
        (slots ?? []).map((slot) => slot.read(props) !== null);
      expect(presence(shadow), text).toEqual(presence(real));
    }
  },
);
