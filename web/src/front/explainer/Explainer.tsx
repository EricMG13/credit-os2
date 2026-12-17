// "What is Credit OS?" below the sign-in screen: a bar that appears once the page has scrolled past it, an
// introduction, and two chapters whose steps change the picture the dot field draws. Every sentence is real
// text and stays in the page (the ones not current are clipped, not removed); every step is a button.
import { useCallback, useEffect, useRef, useState } from "react";
import { Mark } from "../Mark";
import { viewportSize } from "../field/ratio";
import type { Picture } from "../field/scenes";
import { flowGeo } from "../field/scenes/flow";
import { dims } from "../field/scenes/grid";
import { laneGeo } from "../field/scenes/lanes";
import {
  AI_TITLE,
  AUDIENCE,
  FLOW_TITLE,
  HEADLINE,
  LANES,
  LEAD,
  NAV,
  REPAIR,
  STAGES,
  STEPS,
} from "./copy";
import { scrollBehavior } from "./motion";

interface Props {
  onSignIn: () => void;
  onPicture: (picture: Picture) => void;
}
type Chapter = "intro" | "flow" | "ai";
interface View {
  /** The chapter the bar marks. */
  nav: string;
  stage: number;
  step: number;
}

// The explainer is a labelled region of its own below the page's one <main>; the bar's chapter list shares the name.
const NAV_LABEL = "What is Credit OS";
// The bar can be used once the page has scrolled past this share of the window's height.
const BAR_AFTER = 0.75;
// A chapter counts as reached this share of a window before its top.
const REACH = 0.5;
// A scroll the page started has arrived within this many pixels of where it was going.
const ARRIVED = 4;
interface BarChapter {
  key: "flow" | "ai";
  label: string;
}
// W3's chapters in the bar; the others come with the second half.
const BAR_CHAPTERS = NAV.flatMap(([key, label]): BarChapter[] =>
  key === "flow" || key === "ai" ? [{ key, label }] : [],
);

const mark = (index: number, now: number) =>
  index === now ? "now" : index < now ? "was" : undefined;
const marked = (old: View, key: "flow" | "ai", step: number): View =>
  key === "flow" ? { ...old, nav: key, stage: step } : { ...old, nav: key, step };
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
  const [intro, flow, ai] = [place("intro"), place("flow"), place("ai")];
  const through = (chapter: { top: number; span: number }, count: number) =>
    Math.min(Math.floor(unit((y - chapter.top) / Math.max(chapter.span, 1)) * count), count - 1);
  const reached = (chapter: { top: number }) => y >= chapter.top - height * REACH;
  const [stage, step] = [through(flow, STAGES.length), through(ai, STEPS.length)];
  const view = { nav: reached(ai) ? "ai" : reached(flow) ? "flow" : "", stage, step };
  if (reached(ai)) return { view, picture: { scene: "lanes", step } };
  if (reached(flow)) return { view, picture: { scene: "flow", step: stage } };
  return { view, picture: { scene: reached(intro) ? "pages" : "symbol", step: 0 } };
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
    old.nav === next.view.nav && old.stage === next.view.stage && old.step === next.view.step
      ? old
      : next.view,
  );
  ask(feed, next.picture);
}

export function Explainer({ onSignIn, onPicture }: Props) {
  const [size, setSize] = useState(viewportSize);
  const [view, setView] = useState<View>({ nav: "", stage: 0, step: 0 });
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
  const go = (key: Chapter, fraction: number) => {
    const element = sectionOf(key);
    if (!element) return;
    const top = topOf(element) + (element.offsetHeight - window.innerHeight) * fraction;
    hold(top);
    window.scrollTo({ top, behavior: scrollBehavior() });
  };
  // A person picks a step: it is marked and shown at once, and the page scrolls to it.
  const choose = (key: "flow" | "ai", step: number, fraction: number) => {
    setView((old) => marked(old, key, step));
    ask(feed.current, { scene: key === "flow" ? "flow" : "lanes", step });
    go(key, fraction);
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
          {BAR_CHAPTERS.map(({ key, label }) => (
            <button
              type="button"
              key={key}
              aria-current={view.nav === key ? "true" : undefined}
              onClick={() => {
                choose(key, 0, 0);
              }}
            >
              {label}
            </button>
          ))}
        </nav>
        <button
          type="button"
          className="primary small"
          onClick={() => {
            // The page goes back to the form as the home button does.
            arrive(0);
            onSignIn();
          }}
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
              <li key={name} className={mark(k, view.stage)}>
                <button
                  type="button"
                  style={{ left: flow.x(k), top: size.height * 0.265, width: flow.seg }}
                  aria-current={k === view.stage ? "step" : undefined}
                  onClick={() => {
                    choose("flow", k, (k + 0.5) / STAGES.length);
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
                <li key={name} className={mark(i, view.step)}>
                  <button
                    type="button"
                    style={{ left: x, top: y }}
                    aria-current={i === view.step ? "step" : undefined}
                    onClick={() => {
                      choose("ai", i, (i + 0.5) / STEPS.length);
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
    </section>
  );
}
