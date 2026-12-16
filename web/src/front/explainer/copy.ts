// The explainer's words: the frozen copy key, typed. Nothing is retyped here.
import copy from "../keys/explainer-copy.json";

export const STAGES = copy.stages as [name: string, rows: string[], sentence: string][];
