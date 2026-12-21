import { useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { usePageWrite } from "../actions";
import type { SignalGroup } from "../slice";
import { writes } from "../writes";

export function GroupMembershipButton({
  group,
  compact = false,
}: {
  group: Pick<SignalGroup, "id" | "name" | "isMember" | "canJoin">;
  compact?: boolean;
}) {
  const page = usePageWrite();
  const [busy, setBusy] = useState(false);
  if (page === null || (!group.isMember && !group.canJoin)) return null;
  const verb = group.isMember ? "Leave" : "Join";
  return (
    <Button
      aria-label={compact ? `${verb}: ${group.name}` : undefined}
      color={group.isMember || compact ? "secondary" : "primary"}
      size="sm"
      isDisabled={busy}
      onPress={() => {
        setBusy(true);
        const write = group.isMember ? writes.leaveGroup : writes.joinGroup;
        void page.send(write(group.id)).finally(() => {
          setBusy(false);
        });
      }}
    >
      {compact ? verb : `${verb} group`}
    </Button>
  );
}
