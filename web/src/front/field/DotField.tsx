// The moving dot field behind the sign-in form: one WebGL2 canvas drawing the company symbol, and a flat
// canvas of its own that shows the still picture where WebGL2, motion or the shaders are not available.
import { type FC, useEffect, useRef } from "react";
import { createDrawing, type Drawing } from "./drawing";
import { canvasRatio } from "./ratio";
import { drawStill } from "./still";

interface Props {
  /** The page turns this on after a sign-in. */
  sweeping: boolean;
  /** Called once when the sweep is over, and then the page leaves. */
  onSwept: () => void;
}

// With no pointer the dots and the symbol are not pulled anywhere.
const NO_POINTER: [number, number] = [-999, -999];
// A picture that stands still shows the symbol settled, not as it loosely starts.
const STILL_SECONDS = 2;
// How quickly the pulled point follows the pointer, per second (about 12% a frame at 60 frames a second).
const FOLLOW = 7.7;
const LONGEST_FRAME_MS = 50;

function startField(moving: HTMLCanvasElement, flat: HTMLCanvasElement) {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const context = moving.getContext("webgl2", {
    alpha: true,
    antialias: false,
    premultipliedAlpha: true,
  });
  const stop = new AbortController();
  let drawing: Drawing | null = null;
  let size = { width: 0, height: 0, ratio: 1 };
  let frame = 0;
  // Both start at the first frame, so the first picture is always second zero.
  let began = -1;
  let last = 0;
  let pointer = NO_POINTER;
  let target = NO_POINTER;

  const measure = () => {
    const [width, height] = [window.innerWidth, window.innerHeight];
    size = { width, height, ratio: canvasRatio(width, height, window.devicePixelRatio) };
  };
  const show = (movingShown: boolean) => {
    moving.hidden = !movingShown;
    flat.hidden = movingShown;
  };
  const showStill = () => {
    cancel();
    drawing = null;
    drawStill(flat, size.width, size.height, size.ratio);
    show(false);
  };
  // Size the canvas and make the drawing for this window; false when the shaders do not build.
  const build = () => {
    drawing?.dispose();
    drawing = null;
    if (!context) return false;
    moving.width = Math.round(size.width * size.ratio);
    moving.height = Math.round(size.height * size.ratio);
    drawing = createDrawing(context, size.width, size.height);
    return drawing !== null;
  };
  const paintOnce = () => {
    drawing?.draw({ seconds: STILL_SECONDS, sweep: 0, pointer: NO_POINTER });
  };
  const cancel = () => {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
  };
  const schedule = () => {
    if (!frame && drawing && !reduced && !document.hidden) frame = requestAnimationFrame(tick);
  };
  const tick = (now: number) => {
    frame = 0;
    if (!drawing || document.hidden) return;
    if (began < 0) [began, last] = [now, now];
    const dt = Math.min(now - last, LONGEST_FRAME_MS) / 1000;
    last = now;
    const k = 1 - Math.exp(-dt * FOLLOW);
    pointer = [
      pointer[0] + (target[0] - pointer[0]) * k,
      pointer[1] + (target[1] - pointer[1]) * k,
    ];
    drawing.draw({ seconds: (now - began) / 1000, sweep: 0, pointer });
    schedule();
  };
  const begin = () => {
    if (reduced) paintOnce();
    else schedule();
  };

  measure();
  if (context && build()) {
    show(true);
    begin();
  } else showStill();

  const on = (where: EventTarget, type: string, listener: (event: Event) => void) => {
    where.addEventListener(type, listener, { signal: stop.signal });
  };
  on(window, "resize", () => {
    measure();
    if (!flat.hidden) showStill();
    else if (build()) begin();
    else showStill();
  });
  on(document, "visibilitychange", () => {
    if (document.hidden) cancel();
    else {
      last = performance.now();
      schedule();
    }
  });
  if (!reduced)
    on(window, "pointermove", (event) => {
      const { clientX, clientY } = event as PointerEvent;
      if (!Number.isFinite(clientX) || !Number.isFinite(clientY)) return;
      target = [clientX, clientY];
      if (pointer[0] < 0) pointer = target;
    });
  on(moving, "webglcontextlost", (event) => {
    event.preventDefault();
    showStill();
  });
  on(moving, "webglcontextrestored", () => {
    if (build()) {
      show(true);
      begin();
    }
  });

  return () => {
    stop.abort();
    cancel();
    drawing?.dispose();
  };
}

// The sweep (the page's `sweeping` and `onSwept`) is not wired yet: this component does not read its props.
export const DotField: FC<Props> = () => {
  const moving = useRef<HTMLCanvasElement>(null);
  const flat = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (moving.current && flat.current) return startField(moving.current, flat.current);
    return undefined;
  }, []);
  return (
    <>
      <canvas ref={moving} className="dotfield" aria-hidden="true" />
      <canvas ref={flat} className="dotfield" aria-hidden="true" hidden />
    </>
  );
};
