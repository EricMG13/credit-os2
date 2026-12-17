// The explainer's words: the frozen copy key, typed. Nothing is retyped here.
import copy from "../keys/explainer-copy.json";

export const STAGES = copy.stages as [name: string, rows: string[], sentence: string][];
export const STEPS = copy.steps as [name: string, sentence: string][];
export const NAV = copy.nav as [key: string, label: string][];
export const LANES = copy.lanes;

const WORDS = copy.strings as [string, string, string, string, string, string, ...string[]];
export const [HEADLINE, LEAD, AUDIENCE, FLOW_TITLE, AI_TITLE, REPAIR] = WORDS;
