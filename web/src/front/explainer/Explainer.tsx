// "What is Credit OS?" below the sign-in screen: a bar that appears once the page has scrolled past it, an
// introduction, and two chapters whose steps change the picture the dot field draws. Every sentence is real
// text and stays in the page (the ones not current are clipped, not removed); every step is a button.
import { useEffect, useRef, useState } from "react";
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
function readScroll(): { view: View; picture: Picture } {
  const [y, height] = [window.scrollY, window.innerHeight];
  const place = (key: Chapter) => {
    const element = sectionOf(key);
    const span = (element?.offsetHeight ?? 0) - height;
    return { top: element ? topOf(element) : Infinity, span };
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

export function Explainer({ onSignIn, onPicture }: Props) {
  const [size, setSize] = useState(viewportSize);
  const [view, setView] = useState<View>({ nav: "", stage: 0, step: 0 });
  const [usable, setUsable] = useState(false);
  const feed = useRef<Feed>({ send: onPicture, last: "symbol/0" });
  // Where a scroll the page started is going: until it arrives, the steps it passes are not marked.
  const arriving = useRef<number | null>(null);
  useEffect(() => {
    feed.current.send = onPicture;
  });
  useEffect(() => {
    const stop = new AbortController();
    const listen = (type: string, handler: () => void) => {
      window.addEventListener(type, handler, { signal: stop.signal, passive: true });
    };
    const update = () => {
      setUsable(window.scrollY > window.innerHeight * BAR_AFTER);
      if (arriving.current !== null) {
        if (Math.abs(window.scrollY - arriving.current) > ARRIVED) return;
        arriving.current = null;
      }
      const next = readScroll();
      setView((old) =>
        old.nav === next.view.nav && old.stage === next.view.stage && old.step === next.view.step
          ? old
          : next.view,
      );
      ask(feed.current, next.picture);
    };
    listen("scroll", update);
    listen("resize", () => {
      setSize(viewportSize());
      update();
    });
    // A scroll that ends short, or a person who takes over, ends the wait.
    listen("scrollend", () => {
      arriving.current = null;
      update();
    });
    for (const type of ["wheel", "touchstart", "keydown"])
      listen(type, () => {
        arriving.current = null;
      });
    return () => {
      stop.abort();
    };
  }, []);

  const d = dims(size.width, size.height);
  const [flow, lanes] = [flowGeo(d), laneGeo(d)];
  const pin = { height: size.height };
  const aiWidth = Math.min(size.width * 0.62, 820);
  const go = (key: Chapter, fraction: number) => {
    const element = sectionOf(key);
    if (!element) return;
    const top = topOf(element) + (element.offsetHeight - window.innerHeight) * fraction;
    arriving.current = top;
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
    <div id="explainer" className="what">
      <header
        className={usable ? "bar on" : "bar"}
        style={{ paddingInline: d.margin }}
        inert={!usable}
      >
        <button
          type="button"
          className="home"
          onClick={() => {
            arriving.current = 0;
            window.scrollTo({ top: 0, behavior: scrollBehavior() });
          }}
        >
          <Mark />
          <span>Credit OS</span>
        </button>
        <nav aria-label="What is Credit OS">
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
        <button type="button" className="primary small" onClick={onSignIn}>Sign in</button>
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
          <h2 className="head" style={{ left: d.margin }}>{FLOW_TITLE}</h2>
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
                <p className="say" style={{ left: d.margin }}>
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
          <h2 className="head ai" style={{ left: d.margin, width: aiWidth }}>{AI_TITLE}</h2>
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
                  <p className="stepsay" style={{ left: d.margin }}>{sentence}</p>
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
    </div>
  );
}
