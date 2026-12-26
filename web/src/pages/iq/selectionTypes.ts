export interface WorkspaceFlagsReply {
  workspacePreview: boolean;
  previewSendEnabled: boolean;
  selectionWritesEnabled: boolean;
  activeModel: {
    id: "copilot-luna-xhigh";
    label: "Luna · Extra high";
    vendor: "OpenAI";
    family: "GPT-6 Luna";
    route: "via Copilot";
    thinking: "Extra high";
  };
  catalogAlternatives: readonly {
    id: string;
    label: string;
    vendor: string;
    route: string;
    disabledReason: "Admin approval required" | "Unavailable on this connection";
  }[];
}
export interface SaveCapabilityReply {
  createOperationId: string;
  expiresAt: string;
}
export interface PickerContext {
  metric?: string;
  basis?: string;
  periodKind?: string;
  periodEnd?: string;
  valuationDate?: string;
  cutOff?: string;
  unit?: string;
  currency?: string;
  termsDescription?: string;
}
export interface SelectionMember {
  issuerId: string;
  displayName: string;
  instrumentIds: readonly string[];
}
export interface SelectionSummary {
  subjectIssuerId: string;
  members: readonly SelectionMember[];
  metric: string;
  basis?: string;
  periodKind: string;
  periodEnd?: string;
  valuationDate?: string;
  cutOff: string;
  unit?: string;
  currency?: string;
  termsDescription?: string;
}
export interface ReturnContextInput {
  originatingRoute: string;
  focusColumn?: string;
  focusTarget?: { role: string; rowId: string };
  scrollPosition?: { anchorRowKey: string | null; anchorOffsetPx: number };
}
export interface SelectionCreateRequest {
  operationId: string;
  sourceRef: string;
  expectedSourceRevision?: string;
  memberChoices: readonly { issuerId: string; instrumentIds: readonly string[] }[];
  subjectIssuerId?: string;
  metric?: string;
  basis?: string;
  periodKind?: string;
  periodEnd?: string;
  valuationDate?: string;
  cutOff?: string;
  unit?: string;
  currency?: string;
  returnContext?: ReturnContextInput;
  continuesRef?: string;
}
export interface SelectionReadyReply {
  selectionRef: string;
  selectionVersion: number;
  outcome: "ready";
  summary: SelectionSummary;
  viewRevisionRef?: string;
  refreshOperationId?: string;
}
export interface SelectionChangedReply {
  selectionRef: string;
  selectionVersion: number;
  outcome: "changed";
  summary: SelectionSummary;
  offers: readonly ["usePinned", "refresh", "return"];
  viewRevisionRef: string;
  refreshOperationId?: string;
}
export interface SelectionNeedsIndependentReply {
  selectionRef: string;
  selectionVersion: number;
  outcome: "needsIndependentSelection";
  pickerContext?: PickerContext;
}
export type SelectionOutcomeReply =
  | SelectionReadyReply
  | SelectionChangedReply
  | SelectionNeedsIndependentReply;
export interface SelectionResolveRequest {
  selectionRef: string;
}
export interface SelectionRefreshRequest {
  operationId: string;
  selectionRef: string;
  expectedSelectionVersion: number;
  expectedViewRevision: string;
}
export interface SelectionReturnRequest {
  selectionRef: string;
}
export interface ReturnViewProjection {
  originatingRoute: string;
  screenId?: string;
  listId?: string;
  filters: readonly unknown[];
  labels: readonly string[];
  sort: readonly unknown[];
  columns: readonly string[];
  focusColumn?: string;
  rowOrder: readonly string[];
  rankByRow: Readonly<Record<string, number>>;
  selectedRows: readonly string[];
  focusTarget?: { role: string; rowId: string } | null;
  scrollPosition: { anchorRowKey: string | null; anchorOffsetPx: number };
}
export interface SelectionReturnReply {
  returnView: ReturnViewProjection;
  viewLabel: string;
  viewChanged: boolean;
}
export interface SelectionChooserRequest {
  query: string;
  chooserRef?: string;
}
export interface SelectionChooserEntry {
  issuerId: string;
  displayName: string;
  distinguisher?: string;
  instruments: readonly { instrumentId: string; displayName: string }[];
}
export interface SelectionChooserReply {
  chooserRef: string;
  expiresAt: string;
  operationId: string;
  entries: readonly SelectionChooserEntry[];
  more: boolean;
}
export interface StarterItem {
  text: string;
  topic?: { issuerId: string; displayName: string };
  basisKind: "independent" | "list";
  starterHandle: string;
}
export interface StartersReply {
  starters: readonly StarterItem[];
}
export interface StarterActivateRequest {
  starterHandle: string;
  sessionId: string;
}
export interface StarterActivateReply {
  starterHandle: string;
}
export interface StarterDiscardRequest {
  sessionId: string;
}
export interface StarterDiscardReply {
  discarded: true;
}
export interface SelectionWireBinding {
  selectionRef: string;
  selectionVersion: number;
}
export interface TerminalRefusalPoll {
  id: number;
  state: "refused";
  message: "Couldn’t send";
}
