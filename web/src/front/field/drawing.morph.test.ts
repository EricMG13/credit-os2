// A figure changed while the dots are still moving: they set off from where they are (W3-03, mx-precise L3),
// and the figures' dots are made once per size (mx-precise L2).
import { describe, expect, it } from "vitest";
import { glStateOf, installDoubles } from "./canvasDouble";
import { createDrawing } from "./drawing";
import { dotReads, recordGl, sameReads, type GlLog } from "./glRecorder";
import { shownDots, sceneDots } from "./scenes";

installDoubles();

const FRAME = { sweep: 0, pointer: [-999, -999] as const };

function recorded() {
  const canvas = document.createElement("canvas");
  const real = canvas.getContext("webgl2") as WebGL2RenderingContext;
  const { gl, log } = recordGl(real);
  return { log, state: glStateOf(canvas), drawing: createDrawing(gl, 1440, 900) };
}
/** Where the dot pass sets off from, as of its last draw: attribute 0, the start of the morph. */
const startOf = (log: GlLog) => dotReads(log)[0] as Float32Array;

describe("a figure changed part way through a morph", () => {
  it("sets off from where the dots are, not from the figure they were going to", () => {
    // Wrong (before the fix): the start is the buffer of the figure the dots had not reached.
    const { log, drawing } = recorded();
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.setScene("pages");
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.draw({ ...FRAME, seconds: 1.5 });
    drawing?.setScene("flow");
    drawing?.draw({ ...FRAME, seconds: 1.5 });
    const start = startOf(log);
    expect(start).toHaveLength(sceneDots("pages", 1440, 900).length);
    expect(sameReads([start], [sceneDots("pages", 1440, 900)])).toBe(false);
    expect(sameReads([start], [sceneDots("symbol", 1440, 900)])).toBe(false);
    expect(start.every(Number.isFinite)).toBe(true);
  });

  it("sets off from the figure reached when the morph before it is over", () => {
    const { log, drawing } = recorded();
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.setScene("pages");
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.draw({ ...FRAME, seconds: 3 });
    drawing?.setScene("flow");
    drawing?.draw({ ...FRAME, seconds: 3 });
    expect(sameReads([startOf(log)], [sceneDots("pages", 1440, 900)])).toBe(true);
  });

  it("frees the buffer that holds the caught dots with the rest", () => {
    const { state, drawing } = recorded();
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.setScene("pages");
    drawing?.draw({ ...FRAME, seconds: 1 });
    drawing?.setScene("lanes");
    drawing?.setScene("symbol");
    drawing?.dispose();
    expect(state.of("buffer").filter((o) => !state.deleted.has(o))).toEqual([]);
  });
});

describe("the dots of a figure", () => {
  it("are made once for a size and again for another", () => {
    const first = shownDots("pages", 1440, 900);
    expect(shownDots("pages", 1440, 900)).toBe(first);
    expect(first).toEqual(sceneDots("pages", 1440, 900));
    const other = shownDots("pages", 1024, 640);
    expect(other).not.toBe(first);
    expect(other).toEqual(sceneDots("pages", 1024, 640));
  });
});
