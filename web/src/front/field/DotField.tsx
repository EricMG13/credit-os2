// The moving dot field behind the sign-in form: one WebGL2 canvas drawing the company symbol, and a flat
// canvas of its own that shows the still picture where WebGL2, motion or the shaders are not available.
import { useEffect, useRef, useSyncExternalStore } from "react";
import { createDrawing, type Drawing } from "./drawing";
import { canvasRatio, viewportSize } from "./ratio";
import { DEFAULT_PICTURE, type Picture } from "./scenes";
import { drawStill } from "./still";

interface Props {
  /** The page turns this on after a sign-in. */
  sweeping: boolean;
  /** Called once when the sweep is over, and then the page leaves. */
  onSwept: () => void;
  /** The figure to show, and the step of its chapter: the symbol until the explainer asks for another. */
  picture?: Picture;
  /** The visitor paused the animated background. */
  paused?: boolean;
}

// With no pointer the dots and the symbol are not pulled anywhere.
const NO_POINTER: [number, number] = [-999, -999];
// A picture that stands still shows the symbol settled, not as it loosely starts.
const STILL_SECONDS = 2;
// How quickly the pulled point follows the pointer, per second (about 12% a frame at 60 frames a second).
const FOLLOW = 7.7;
const LONGEST_FRAME_MS = 50;
// The sweep into the Workspace.
const SWEEP_MS = 1100;
// A slow machine: if this many frames in a row average over this many milliseconds, the canvas drops to
// ratio 1; if that happens again, the field goes still.
const SLOW_FRAMES = 90;
const SLOW_MS = 40;
// A timer ends a sweep that gets no frames, this long after it should have ended.
const BACKSTOP_MS = 250;
// The symbol pass fades as the page scrolls: whole until 4% of the window's height, gone 30% later.
const HERO_FROM = 0.04;
const HERO_SPAN = 0.3;
const heroAt = (scrolled: number, height: number) =>
  Math.min(Math.max(1 - (scrolled - height * HERO_FROM) / (height * HERO_SPAN), 0), 1);

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
const prefersReducedMotion = () => window.matchMedia(REDUCED_MOTION).matches;
const watchReducedMotion = (notify: () => void) => {
  const query = window.matchMedia(REDUCED_MOTION);
  query.addEventListener("change", notify);
  return () => {
    query.removeEventListener("change", notify);
  };
};

function startField(
  moving: HTMLCanvasElement,
  flat: HTMLCanvasElement,
  onSwept: () => void,
  still: boolean,
) {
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
  let sweeping = false;
  let sweepFrom = -1;
  let swept = false;
  let ratioCap = Infinity;
  let stepped = false;
  // The gaps between the last 90 frames, and the frame before the latest.
  let gaps: number[] = [];
  let gapTotal = 0;
  let previousFrame = -1;
  let givenUp = false;
  let backstop: ReturnType<typeof setTimeout> | undefined;
  let pointer = NO_POINTER;
  let target = NO_POINTER;
  let picture = DEFAULT_PICTURE;
  let hero = 1;

  const measure = () => {
    const { width, height } = viewportSize();
    const ratio = Math.min(canvasRatio(width, height, window.devicePixelRatio), ratioCap);
    size = { width, height, ratio };
    hero = heroAt(window.scrollY, height);
  };
  const show = (movingShown: boolean) => {
    moving.hidden = !movingShown;
    flat.hidden = movingShown;
  };
  // The one way out of a sweep, guarded so the page hears it once.
  const finish = () => {
    if (swept) return;
    swept = true;
    clearTimeout(backstop);
    onSwept();
  };
  const showStill = () => {
    cancel();
    // Frames have stopped: the next one is not a gap, and what the drawing made is freed.
    previousFrame = -1;
    drawing?.dispose();
    drawing = null;
    drawStill(flat, size.width, size.height, size.ratio, picture);
    show(false);
    if (sweeping) finish();
  };
  // Size the canvas and make the drawing for this window; false when the shaders do not build.
  const build = () => {
    drawing?.dispose();
    drawing = null;
    if (!context) return false;
    // Rounded down, so the canvas never holds more pixels than the budget.
    moving.width = Math.floor(size.width * size.ratio);
    moving.height = Math.floor(size.height * size.ratio);
    drawing = createDrawing(context, size.width, size.height);
    // A new drawing starts on the symbol: put it on the figure the page is at.
    drawing?.setScene(picture.scene, picture.step, true, !still);
    return drawing !== null;
  };
  const current = () => drawing;
  // A sweep shows the whole symbol whatever the scroll: it ends on the Workspace's ground.
  const heroNow = () => (sweeping ? 1 : hero);
  const paintOnce = () => {
    drawing?.draw({ seconds: STILL_SECONDS, sweep: 0, pointer: NO_POINTER, hero: heroNow() });
  };
  const cancel = () => {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
  };
  const schedule = () => {
    if (!frame && drawing && !still && !document.hidden) frame = requestAnimationFrame(tick);
  };
  // Any 90 frames in a row: the last 90 gaps. Time with no frames (hidden, lost, still) is not a gap.
  const watchSpeed = (now: number) => {
    if (previousFrame >= 0) {
      const gap = Math.max(0, now - previousFrame);
      gaps.push(gap);
      gapTotal += gap;
      if (gaps.length > SLOW_FRAMES) gapTotal -= gaps.shift() ?? 0;
    }
    previousFrame = now;
    if (gaps.length < SLOW_FRAMES || gapTotal / SLOW_FRAMES <= SLOW_MS) return;
    gaps = [];
    gapTotal = 0;
    if (stepped) {
      givenUp = true;
      showStill();
    } else {
      stepped = true;
      ratioCap = 1;
      measure();
      if (!build()) showStill();
    }
  };
  const tick = (now: number) => {
    frame = 0;
    if (!drawing || document.hidden) return;
    if (began < 0) [began, last] = [now, now];
    watchSpeed(now);
    const dt = Math.min(Math.max(0, now - last), LONGEST_FRAME_MS) / 1000;
    last = now;
    const k = 1 - Math.exp(-dt * FOLLOW);
    pointer = [
      pointer[0] + (target[0] - pointer[0]) * k,
      pointer[1] + (target[1] - pointer[1]) * k,
    ];
    const sweep = sweepFrom < 0 ? 0 : Math.min(Math.max((now - sweepFrom) / SWEEP_MS, 0), 1);
    // The speed check above may have changed or dropped the drawing.
    current()?.draw({ seconds: (now - began) / 1000, sweep, pointer, hero: heroNow() });
    if (sweep >= 1) finish();
    else schedule();
  };
  const begin = () => {
    if (still) paintOnce();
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
    if (document.hidden) {
      cancel();
      previousFrame = -1;
      if (sweeping) finish();
    } else {
      last = performance.now();
      schedule();
    }
  });
  if (!still)
    on(window, "pointermove", (event) => {
      const { clientX, clientY } = event as PointerEvent;
      if (!Number.isFinite(clientX) || !Number.isFinite(clientY)) return;
      target = [clientX, clientY];
      if (pointer[0] < 0) pointer = target;
    });
  on(window, "scroll", () => {
    const next = heroAt(window.scrollY, size.height);
    if (next === hero) return;
    hero = next;
    // A still picture is drawn when something changes: the fade is one of them.
    if (still && drawing) paintOnce();
  });
  on(moving, "webglcontextlost", (event) => {
    event.preventDefault();
    showStill();
  });
  on(moving, "webglcontextrestored", () => {
    // A field given up as slow stays still.
    if (!givenUp && build()) {
      show(true);
      begin();
    }
  });

  return {
    // The explainer asks for another figure, or another step of the one shown.
    show(next: Picture) {
      if (next.scene === picture.scene && next.step === picture.step) return;
      picture = next;
      if (!flat.hidden) drawStill(flat, size.width, size.height, size.ratio, picture);
      else if (drawing) {
        drawing.setScene(picture.scene, picture.step, still);
        if (still) paintOnce();
      }
    },
    // The page signed a person in: run the sweep, or leave at once where there is nothing to sweep.
    sweep() {
      sweeping = true;
      if (!drawing || still || document.hidden) finish();
      else {
        sweepFrom = performance.now();
        backstop = setTimeout(finish, SWEEP_MS + BACKSTOP_MS);
      }
    },
    stop() {
      stop.abort();
      clearTimeout(backstop);
      cancel();
      drawing?.dispose();
    },
  };
}

export function DotField({ sweeping, onSwept, picture = DEFAULT_PICTURE, paused = false }: Props) {
  const reduced = useSyncExternalStore(watchReducedMotion, prefersReducedMotion);
  const still = reduced || paused;
  const moving = useRef<HTMLCanvasElement>(null);
  const flat = useRef<HTMLCanvasElement>(null);
  const heard = useRef(onSwept);
  const field = useRef<ReturnType<typeof startField> | null>(null);
  useEffect(() => {
    heard.current = onSwept;
  });
  useEffect(() => {
    if (!moving.current || !flat.current) return undefined;
    const started = startField(
      moving.current,
      flat.current,
      () => {
        heard.current();
      },
      still,
    );
    field.current = started;
    return () => {
      field.current = null;
      started.stop();
    };
  }, [still]);
  // A replacement field starts on the symbol. Restore the current chapter before any sweep.
  useEffect(() => {
    field.current?.show(picture);
  }, [picture, still]);
  useEffect(() => {
    if (sweeping) field.current?.sweep();
  }, [sweeping, still]);
  const className = sweeping ? "dotfield sweeping" : "dotfield";
  return (
    <>
      <canvas ref={moving} className={className} aria-hidden="true" />
      <canvas ref={flat} className={className} aria-hidden="true" hidden />
    </>
  );
}
