// "What is Credit OS?" below the sign-in screen: a bar that appears once the page has scrolled past it, an
// introduction, and chapters whose steps change the picture the dot field draws. Every sentence is real
// text and stays in the page (the ones not current are clipped, not removed); every step is a button.
import { useCallback, useEffect, useRef, useState } from "react";
import { Mark } from "../Mark";
import { viewportSize } from "../field/ratio";
import type { Picture } from "../field/scenes";
import { flowGeo } from "../field/scenes/flow";
import { at, dims } from "../field/scenes/grid";
import { laneGeo } from "../field/scenes/lanes";
import { Closing } from "./Closing";
import {
  AI_TITLE,
  AUDIENCE,
  FLOW_TITLE,
  HEADLINE,
  LANES,
  LEAD,
  NAV,
  PARTS,
  REPAIR,
  STAGES,
  STEPS,
  type ChapterLink,
} from "./copy";
import { scrollBehavior } from "./motion";
import { PART_SCENES, Parts } from "./Parts";
import { TextExplainer } from "./TextExplainer";
import { TRACE_BREAKS, TRACE_TARGETS, Trace } from "./Trace";

interface Props {
  onSignIn: () => void;
  onPicture: (picture: Picture) => void;
}
type Chapter = "intro" | ChapterLink;
type StepChapter = Exclude<ChapterLink, "gain">;
type View = { nav: ChapterLink | "" } & Record<StepChapter, number>;
const FIRST_VIEW: View = { nav: "", flow: 0, ai: 0, trace: 0, parts: 0 };

// The explainer is a labelled region of its own below the page's one <main>; the bar's chapter list shares the name.
const NAV_LABEL = "What is Credit OS";
// The bar appears after the hero. The next chapter takes over half a window before it starts.
const BAR_AFTER = 0.75;
const REACH = 0.5;
// Treat a scroll that lands within four pixels as having arrived.
const ARRIVED = 4;
const SCENES = { flow: "flow", ai: "lanes", trace: "trace", gain: "end" } as const;

const mark = (index: number, now: number) =>
  index === now ? "now" : index < now ? "was" : undefined;
const pictureOf = (key: ChapterLink, step: number): Picture =>
  key === "parts" ? { scene: at(PART_SCENES, step), step: 0 } : { scene: SCENES[key], step };
const unit = (value: number) => Math.min(Math.max(value, 0), 1);
const sectionOf = (key: Chapter) => document.getElementById(`explainer-${key}`);
const topOf = (element: HTMLElement) => element.getBoundingClientRect().top + window.scrollY;

/** What the scroll position says: the chapter and its step, and the picture that goes with them. */
function readScroll(y = window.scrollY): { view: View; picture: Picture } {
  const height = window.innerHeight;
  const place = (key: Chapter) => {
    const element = sectionOf(key);
    // A section with no height has not been laid out (or is not shown): it is never reached.
    const laid = element !== null && element.offsetHeight > 0;
    return { top: laid ? topOf(element) : Infinity, span: (element?.offsetHeight ?? 0) - height };
  };
  const chapters = {
    flow: place("flow"),
    ai: place("ai"),
    trace: place("trace"),
    parts: place("parts"),
    gain: place("gain"),
  };
  const progress = (key: StepChapter) => {
    const { top, span } = chapters[key];
    return unit((y - top) / Math.max(span, 1));
  };
  const through = (key: StepChapter, count: number) =>
    Math.min(Math.floor(progress(key) * count), count - 1);
  const reached = ({ top }: { top: number }) => y >= top - height * REACH;
  const nav = NAV.filter(([key]) => reached(chapters[key])).at(-1)?.[0] ?? "";
  const traced = progress("trace");
  const view: View = {
    nav,
    flow: through("flow", STAGES.length),
    ai: through("ai", STEPS.length),
    trace: TRACE_BREAKS.filter((fraction) => traced >= fraction).length,
    parts: through("parts", PARTS.length),
  };
  const picture: Picture = nav
    ? pictureOf(nav, nav === "gain" ? 0 : view[nav])
    : { scene: reached(place("intro")) ? "pages" : "symbol", step: 0 };
  return { view, picture };
}

/** What the page last asked the field to show, so a picture is asked for once. */
interface Feed {
  send: (picture: Picture) => void;
  last: string;
}
function ask(feed: Feed, picture: Picture) {
  const key = `${picture.scene}/${String(picture.step)}`;
  if (key === feed.last) return;
  feed.last = key;
  feed.send(picture);
}

/** Show what a position says: the view the bar and steps mark, and the picture the field draws. */
function apply(
  next: { view: View; picture: Picture },
  setView: (update: (old: View) => View) => void,
  feed: Feed,
) {
  setView((old) =>
    old.nav === next.view.nav &&
    old.flow === next.view.flow &&
    old.ai === next.view.ai &&
    old.trace === next.view.trace &&
    old.parts === next.view.parts
      ? old
      : next.view,
  );
  ask(feed, next.picture);
}

export function Explainer({ narrow = false, ...props }: Props & { narrow?: boolean }) {
  return narrow ? (
    <TextExplainer label={NAV_LABEL} onSignIn={props.onSignIn} />
  ) : (
    <WideExplainer {...props} />
  );
}

function WideExplainer({ onSignIn, onPicture }: Props) {
  const [size, setSize] = useState(viewportSize);
  const [view, setView] = useState(FIRST_VIEW);
  const [usable, setUsable] = useState(false);
  const feed = useRef<Feed>({ send: onPicture, last: "" });
  // Keep the selected view until the scroll arrives or moves away from its closest point.
  const arriving = useRef<{ top: number; start: number; best: number } | null>(null);
  const aiTitle = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    feed.current.send = onPicture;
  });
  const update = useCallback(() => {
    const going = arriving.current;
    if (going !== null) {
      const distance = Math.abs(window.scrollY - going.top);
      if (distance > ARRIVED && distance <= going.best + ARRIVED) {
        going.best = Math.min(going.best, distance);
        return;
      }
      arriving.current = null;
    }
    setUsable(window.scrollY > window.innerHeight * BAR_AFTER);
    apply(readScroll(), setView, feed.current);
  }, []);
  useEffect(() => {
    const stop = new AbortController();
    const listen = (type: string, handler: () => void) => {
      window.addEventListener(type, handler, { signal: stop.signal, passive: true });
    };
    listen("scroll", update);
    listen("resize", () => {
      setSize(viewportSize());
    });
    // A scroll that ends short, or a person who takes over, ends the wait.
    listen("scrollend", () => {
      const going = arriving.current;
      // An earlier scroll can finish after a chapter button starts a new one.
      if (
        going &&
        going.start === window.scrollY &&
        going.best === Math.abs(going.top - going.start)
      ) {
        return;
      }
      arriving.current = null;
      update();
    });
    // A person who takes over (a wheel, a touch, a key, or a press on the scroll bar) ends the wait.
    for (const type of ["wheel", "touchstart", "keydown", "pointerdown"])
      listen(type, () => {
        if (arriving.current === null) return;
        arriving.current = null;
        update();
      });
    // The step sentences of "How it uses AI" begin under its heading, whatever lines the heading takes.
    const title = aiTitle.current;
    const section = sectionOf("ai");
    const fit = () => {
      if (!title || !section) return;
      section.style.setProperty("--ai-head", `${String(title.offsetHeight)}px`);
    };
    fit();
    listen("resize", fit);
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (title) watch?.observe(title);
    return () => {
      watch?.disconnect();
      stop.abort();
    };
  }, [update]);
  useEffect(() => {
    // Read the section heights after React commits the initial or resized layout.
    let current = true;
    queueMicrotask(() => {
      if (current) update();
    });
    return () => {
      current = false;
    };
  }, [size, update]);

  const d = dims(size.width, size.height);
  const [flow, lanes] = [flowGeo(d), laneGeo(d)];
  const pin = { height: size.height };
  const aiWidth = Math.min(size.width * 0.62, 820);
  // Wait for a scroll to `top`, if it will scroll at all: a page already there gets no scroll and no
  // scrollend, so nothing would end the wait.
  const hold = (top: number) => {
    const start = window.scrollY;
    const distance = Math.abs(start - top);
    arriving.current = distance > ARRIVED ? { top, start, best: distance } : null;
  };
  // A scroll the page starts shows its destination at once, then waits for it.
  const arrive = (top: number) => {
    setUsable(top > window.innerHeight * BAR_AFTER);
    apply(readScroll(top), setView, feed.current);
    hold(top);
  };
  const go = (key: ChapterLink, fraction = 0, step = 0) => {
    const element = sectionOf(key);
    if (!element) return;
    // Show the selection as soon as the button is pressed, even during a smooth scroll.
    setView((old) => key === "gain" ? { ...old, nav: key } : { ...old, nav: key, [key]: step });
    ask(feed.current, pictureOf(key, step));
    const top = topOf(element) + (element.offsetHeight - window.innerHeight) * fraction;
    hold(top);
    window.scrollTo({ top, behavior: scrollBehavior() });
  };
  const returnToSignIn = () => {
    arrive(0);
    onSignIn();
  };
  const [repairFrom, repairTo] = [lanes.p(3), lanes.p(4)];

  return (
    <section id="explainer" className="what" aria-label={NAV_LABEL}>
      <header
        className={usable ? "bar on" : "bar"}
        style={{ paddingInline: d.margin }}
        inert={!usable}
      >
        <button
          type="button"
          className="home"
          onClick={() => {
            arrive(0);
            window.scrollTo({ top: 0, behavior: scrollBehavior() });
          }}
        >
          <Mark />
          <span>Credit OS</span>
        </button>
        <nav aria-label={NAV_LABEL}>
          {NAV.map(([key, label]) => (
            <button
              type="button"
              key={key}
              aria-current={view.nav === key ? "true" : undefined}
              onClick={() => {
                go(key);
              }}
            >
              {label}
            </button>
          ))}
        </nav>
        <button
          type="button"
          className="primary small"
          onClick={returnToSignIn}
        >
          Sign in
        </button>
      </header>

      <section id="explainer-intro" className="chap" style={{ height: size.height * 1.35 }}>
        <div className="pin" style={pin}>
          <div
            className="intro"
            style={{ left: d.margin, width: Math.min(size.width * 0.46 - d.margin + 20, 620) }}
          >
            <h2>{HEADLINE}</h2>
            <p>{LEAD}</p>
            <p className="dim">{AUDIENCE}</p>
          </div>
        </div>
      </section>

      <section id="explainer-flow" className="chap" style={{ height: size.height * 3.4 }}>
        <div className="pin" style={pin}>
          <h2 className="head" style={{ left: d.margin, right: d.margin }}>
            {FLOW_TITLE}
          </h2>
          <ol className="stages">
            {STAGES.map(([name, rows, sentence], k) => (
              <li key={name} className={mark(k, view.flow)}>
                <button
                  type="button"
                  style={{ left: flow.x(k), top: size.height * 0.265, width: flow.seg }}
                  aria-current={k === view.flow ? "step" : undefined}
                  onClick={() => {
                    go("flow", (k + 0.5) / STAGES.length, k);
                  }}
                >
                  {name}
                </button>
                <ul>
                  {rows.map((row, i) => (
                    <li
                      key={row}
                      style={{
                        left: flow.x(k),
                        width: flow.cw,
                        bottom: size.height - flow.y(k, i) + (rows.length === 1 ? 5 : 2.4) * d.cell,
                      }}
                    >
                      {row}
                    </li>
                  ))}
                </ul>
                <p className="say" style={{ left: d.margin, right: d.margin }}>
                  <b aria-hidden="true">{name}</b>
                  {sentence}
                </p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section id="explainer-ai" className="chap" style={{ height: size.height * 3.6 }}>
        <div className="pin" style={pin}>
          <h2 ref={aiTitle} className="head ai" style={{ left: d.margin, width: aiWidth }}>
            {AI_TITLE}
          </h2>
          {LANES.map((name, lane) => (
            <b key={name} className="lane" style={{ left: d.margin, top: lanes.bandY(lane, 0.03) }}>
              {name}
            </b>
          ))}
          <ol className="steps">
            {STEPS.map(([name, sentence], i) => {
              const [x, y] = lanes.p(i);
              return (
                <li key={name} className={mark(i, view.ai)}>
                  <button
                    type="button"
                    style={{ left: x, top: y }}
                    aria-current={i === view.ai ? "step" : undefined}
                    onClick={() => {
                      go("ai", (i + 0.5) / STEPS.length, i);
                    }}
                  >
                    {name}
                  </button>
                  <p className="stepsay" style={{ left: d.margin, right: d.margin }}>
                    {sentence}
                  </p>
                </li>
              );
            })}
          </ol>
          <span
            className="repair"
            style={{
              left: (repairFrom[0] + repairTo[0]) / 2 - 62,
              top: (repairFrom[1] + repairTo[1]) / 2 + 34,
            }}
          >
            {REPAIR}
          </span>
        </div>
      </section>

      <section id="explainer-trace" className="chap">
        <div className="pin" style={pin}>
          <Trace
            layout={d}
            step={view.trace}
            choose={(step) => {
              go("trace", at(TRACE_TARGETS, step), step);
            }}
          />
        </div>
      </section>

      <section id="explainer-parts" className="chap">
        <div className="pin" style={pin}>
          <Parts
            layout={d}
            selected={view.parts}
            choose={(step) => {
              go("parts", (step + 0.6) / PARTS.length, step);
            }}
          />
        </div>
      </section>

      <Closing onSignIn={returnToSignIn} />
    </section>
  );
}
