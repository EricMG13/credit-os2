import type { RefObject } from "react";
import type {
  TranscriptFailure,
  MessageReply,
  TranscriptEntry,
  QueuedItemReply,
  QueueStateReply,
  SessionCapabilitiesReply,
  ToolEventReply,
} from "./api";
import type { ChainMode, SkillItem } from "./apiV2";
import type { EvidenceBreakdown } from "./EvidenceBreakdownCard";
import type { ForkRequest, IqLabel } from "./iq1bApi";
import type { ClaimCheck } from "./PrePublishInspector";

export type ViewMode = "owner" | "admin-audit";
export type InspectorTab = "activity" | "context" | "sources";
export type QueuedItem = QueuedItemReply;
export type QueueState = QueueStateReply;
export type WorkbenchCapabilities = SessionCapabilitiesReply;
export type ProvenancePill = Readonly<Pick<ClaimCheck, "id" | "kind">>;
export type Staleness = { deltaBps: string; summary: string };
export type CompareResult = {
  metric?: string;
  rows: readonly {
    issuer: string;
    value: string | null;
    display: string;
    flag: "Definition mismatch" | null;
  }[];
  median: string | null;
};
export type MessageRetryPayload = {
  topicIds?: string[];
  skillIds?: string[];
  skillTopicId?: string | null;
};
export type ComposerSubmitIntent = { kind: "send" | "queue" | "plan" | "draft"; text: string };
export type ToolEventGroup = Pick<ToolEventReply, "seqKey" | "toolName"> & {
  status: "running" | NonNullable<ToolEventReply["outcome"]>;
  startedAt?: string;
  endedAt?: string;
};

export interface ToolTimelineProps {
  events: readonly ToolEventReply[];
}
export interface StructuredBodyProps {
  body: string;
  viewMode?: ViewMode;
}
export interface MessageListProps<Entry extends TranscriptEntry = MessageReply> {
  messages: readonly Entry[];
  assistantLabel?: string;
  busy?: boolean;
  viewMode?: ViewMode;
  toolEventsByMessageId?: ReadonlyMap<number, readonly ToolEventReply[]>;
  evidenceBreakdowns?: Readonly<Record<string, EvidenceBreakdown>>;
  capabilities?: WorkbenchCapabilities;
  onRetry?: (prompt: string, meta?: MessageRetryPayload) => void;
  onFork?: (req: ForkRequest) => void;
  onNavigate?: (path: string) => void;
}

export type MenuAction = "prev" | "next" | "pick" | "close";
export type PickedTopic = {
  key: string;
  name: string;
  asOf?: string | null;
  publicKey?: string | null;
};

export interface ComposerProps {
  running: boolean;
  stopping?: boolean;
  disabled?: boolean;
  sendDisabled?: boolean;
  value?: string;
  onChange?: (text: string) => void;
  onSend: (text: string) => void;
  onStop?: () => void;
  menuOpen?: boolean;
  menuListId?: string;
  activeOptionId?: string;
  onMenuAction?: (action: MenuAction) => boolean;
  onCursorChange?: (position: number) => void;
  onOpenAttach?: () => void;
  onDropFile?: (file: File) => void;
  onQueue?: (text: string) => void;
  pickedSkillCount?: number;
  mode?: ChainMode;
  onModeChange?: (mode: ChainMode) => void;
}
export interface CommandMenusProps {
  listId: string;
  text: string;
  pickedTopics: readonly PickedTopic[];
  pickedSkills: readonly SkillItem[];
  disabled?: boolean;
  actionRef?: RefObject<((action: MenuAction) => boolean) | null>;
  onMenuStateChange?: (state: { open: boolean; activeOptionId?: string }) => void;
  onPick: (item: PickedTopic | SkillItem, start: number, end: number) => void;
  onRemove: (kind: "topic" | "skill", key: string) => void;
  onSessionError?: (failure: TranscriptFailure) => void;
  cursorPos?: number;
  debounceMs?: number;
}
export interface AttachPopoverProps {
  sessionId?: string;
  rev?: number;
  label?: IqLabel;
  disabled?: boolean;
  droppedFile?: File | null;
  onEnsureSession?: () => Promise<{ id: string; rev: number }>;
  onAttached: (sessionId: string) => void;
  onClose: () => void;
}
export interface QueueTrayProps {
  queue: QueueState;
  disabled?: boolean;
  onCancel: (id: number) => void;
  onEdit?: (id: number, text: string) => Promise<boolean>;
  onResume: () => void;
}
