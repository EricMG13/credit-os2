// The figures the dot field can show, and how lit each is at a step of its chapter.
import { endDots } from "./end";
import { flowDots, FLOW_COUNTS } from "./flow";
import { dims, type Dims } from "./grid";
import { lanesDots, STEP_COUNT } from "./lanes";
import { pagesDots } from "./pages";
import { coverageDots, libraryDots, runsDots, signalDots } from "./parts";
import { symbolDots } from "./symbol";
import { traceDots } from "./trace";

export type SceneName =
  | "symbol"
  | "pages"
  | "flow"
  | "lanes"
  | "trace"
  | "coverage"
  | "library"
  | "signal"
  | "runs"
  | "end";
/** A figure, and the step of its chapter the page is at. */
export interface Picture {
  scene: SceneName;
  step: number;
}
export const DEFAULT_PICTURE: Picture = { scene: "symbol", step: 0 };

const FIGURES: Record<Exclude<SceneName, "symbol">, (d: Dims) => Float32Array> = {
  pages: pagesDots,
  flow: flowDots,
  lanes: lanesDots,
  trace: traceDots,
  coverage: coverageDots,
  library: libraryDots,
  signal: signalDots,
  runs: runsDots,
  end: endDots,
};

/** The figure's 17,000 dots (x, y, light, phase) for a window of this size, the same every time. */
export function sceneDots(scene: SceneName, width: number, height: number): Float32Array {
  if (!(width > 0) || !(height > 0)) return new Float32Array(0);
  return scene === "symbol" ? symbolDots(width, height) : FIGURES[scene](dims(width, height));
}

// The dots of the figures in use, kept for the size they were made for (at most ten figures, about
// 270 KB each): the picture on the moving field, the dots caught part way through a morph and the still
// picture all read them, and a new size drops them.
const kept = new Map<SceneName, Float32Array>();
let keptFor = "";

/** `sceneDots`, made once per figure and size. The caller reads it and never changes it. */
export function shownDots(scene: SceneName, width: number, height: number): Float32Array {
  const size = `${String(width)}x${String(height)}`;
  if (size !== keptFor) {
    kept.clear();
    keptFor = size;
  }
  const known = kept.get(scene);
  if (known) return known;
  const made = sceneDots(scene, width, height);
  kept.set(scene, made);
  return made;
}

/** How the dots are lit: how far along the figure the light has come, the waves across it, their speed and strength. */
export type Light = readonly [head: number, waves: number, speed: number, crest: number];

/** Light grows along a chapter's figure as its steps are reached; the others are lit as a whole. */
export function sceneLight({ scene, step }: Picture): Light {
  switch (scene) {
    case "symbol":
    case "end":
      return [2, 1.2, 0.14, 0.7];
    case "pages":
      return [2, 1, 0.1, 0.8];
    case "flow":
      return [0.1 + ((step + 1) / FLOW_COUNTS.length) * 0.92, 3, 0.35, 0.9];
    case "lanes":
      return [0.02 + ((step + 1) / STEP_COUNT) * 1.02, 2.2, 0.3, 1.1];
    case "trace":
      return [0.28 + Math.min(Math.max(step / 2, 0), 1) * 0.75, 1.5, 0.3, 0.7];
    case "coverage":
      return [2, 1, 0.22, 1];
    case "library":
      return [2, 1, 0.3, 0.8];
    case "signal":
      return [2, 1.4, 0.4, 1.2];
    case "runs":
      return [0.6, 1, 0, 0];
  }
}
