// The explainer's words: the frozen copy key, typed. Nothing is retyped here.
import { at } from "../field/scenes/grid";
import copy from "../keys/explainer-copy.json";

export type ChapterLink = "flow" | "ai" | "trace" | "parts" | "gain";

export const STAGES = copy.stages as [name: string, rows: string[], sentence: string][];
export const STEPS = copy.steps as [name: string, sentence: string][];
export const NAV = copy.nav as [key: ChapterLink, label: string][];
export const LANES = copy.lanes;
export const PARTS = copy.parts as [name: string, sentence: string][];
export const TABLE = copy.table as [label: string, value: string][];
export const ISSUERS = copy.issuers;
export const CHANGE_LABELS = copy.changeLabels as [changed: string, unchanged: string];
export const SIGNAL_NAMES = copy.signalSources;

export const HEADLINE = at(copy.strings, 0);
export const LEAD = at(copy.strings, 1);
export const AUDIENCE = at(copy.strings, 2);
export const FLOW_TITLE = at(copy.strings, 3);
export const AI_TITLE = at(copy.strings, 4);
export const REPAIR = at(copy.strings, 5);
export const TRACE_TITLE = at(copy.strings, 6);
export const TRACE_LEAD = at(copy.strings, 7);
export const RATIO_LABEL = at(copy.strings, 8);
export const TABLE_LABEL = at(copy.strings, 9);
export const FILING_METRIC = at(copy.strings, 10);
export const FILING_LABEL = at(copy.strings, 11);
export const PARTS_TITLE = at(copy.strings, 12);
export const SPREAD = at(copy.strings, 13);
export const LEVERAGE = at(copy.strings, 14);
export const YOUR_ISSUERS = at(copy.strings, 15);
export const RUNS_LABEL = at(copy.strings, 16);
export const GAIN_TITLE = at(copy.strings, 17);
export const MANAGERS = at(copy.strings, 18);
export const MANAGERS_GAIN = at(copy.strings, 19);
export const ANALYSTS = at(copy.strings, 20);
export const ANALYSTS_GAIN = at(copy.strings, 21);
export const REVIEWERS = at(copy.strings, 22);
export const REVIEWERS_GAIN = at(copy.strings, 23);
export const LIMITS_TITLE = at(copy.strings, 24);
export const GAP = at(copy.strings, 25);
export const GAP_LIMIT = at(copy.strings, 26);
export const RUN_START = at(copy.strings, 27);
export const RUN_APPROVAL = at(copy.strings, 28);
export const DECISION = at(copy.strings, 29);
export const DECISION_LIMIT = at(copy.strings, 30);
export const SIGN_IN = at(copy.strings, 31);
