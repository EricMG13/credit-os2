import { DisclosurePanel } from "@animate-ui/react/primitives/react-aria/disclosure";
import {
  AnimatePresence,
  LayoutGroup,
  motion,
  MotionConfig,
  MotionGlobalConfig,
  useIsPresent,
} from "motion/react";
import { useState } from "react";
import type { ReactNode } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { Button, Disclosure } from "react-aria-components";
import { mountInitial } from "../mountInitial";
import { ENVELOPE, SPRING, STAGGER } from "../tokens";
import "../motion.css";
import "virtual:motion-probe.css";

const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
if (reduced) MotionGlobalConfig.skipAnimations = true;

function Scene({ name, label, children }: { name: string; label: string; children: ReactNode }) {
  return (
    <section data-scene={name} aria-labelledby={`scene-${name}`}>
      <h2 id={`scene-${name}`}>{label}</h2>
      {children}
    </section>
  );
}

function ToggleScene({
  name,
  label,
  children,
}: {
  name: string;
  label: string;
  children: (active: boolean) => ReactNode;
}) {
  const [active, setActive] = useState(false);
  return (
    <Scene name={name} label={label}>
      <button
        data-trigger
        type="button"
        onClick={() => {
          flushSync(() => {
            setActive(!active);
          });
        }}
      >
        Toggle {label}
      </button>
      {children(active)}
    </Scene>
  );
}

function LeavingCard() {
  const present = useIsPresent();
  return (
    <motion.div
      data-motion={present ? "" : "leaving"}
      data-sample="outgoing"
      className="tile"
      aria-hidden={!present}
      inert={!present}
      exit={{ opacity: 0 }}
      transition={ENVELOPE}
    >
      Outgoing
    </motion.div>
  );
}

function ExitScene() {
  return (
    <ToggleScene name="exit" label="Presence exit">
      {(active) => (
        <div className="swap">
          <AnimatePresence initial={false}>
            {!active && <LeavingCard key="outgoing" />}
            {active && (
              <motion.div
                key="incoming"
                data-motion
                data-sample="incoming"
                className="tile"
                initial={{ opacity: 0, x: 40, clipPath: "inset(0% 70% 0% 0%)" }}
                animate={{
                  opacity: 1,
                  x: 0,
                  clipPath: "inset(0% 0% 0% 0%)",
                  transitionEnd: { clipPath: "none" },
                }}
                transition={ENVELOPE}
              >
                Incoming
              </motion.div>
            )}
          </AnimatePresence>
          {active && (
            <motion.span
              data-motion="mark"
              data-sample="mark"
              className="mark"
              aria-hidden="true"
              initial={{ opacity: 0.2 }}
              animate={{ opacity: 1 }}
              transition={ENVELOPE}
            />
          )}
        </div>
      )}
    </ToggleScene>
  );
}

function Matrix() {
  return (
    <main data-motion-probe-page>
      <h1>Motion probe</h1>
      <motion.div
        data-motion
        data-sample="mount"
        initial={mountInitial({ opacity: 0 })}
        animate={{ opacity: 1 }}
        transition={ENVELOPE}
      >
        Mount fade
      </motion.div>
      <ToggleScene name="layout" label="Layout reflow">
        {(active) => (
          <div className="track" style={{ justifyContent: active ? "flex-end" : "flex-start" }}>
            <motion.div layout data-motion className="tile" transition={SPRING}>
              Reflow
            </motion.div>
          </div>
        )}
      </ToggleScene>
      <ToggleScene name="layout-id" label="Shared layout marker">
        {(active) => (
          <LayoutGroup id="probe-shared-marker">
            <div className="track">
              {["First", "Second"].map((item, index) => (
                <div key={item} className="slot">
                  {item}
                  {index === Number(active) && (
                    <motion.div
                      layoutId="marker"
                      data-motion
                      className="underline"
                      transition={SPRING}
                    />
                  )}
                </div>
              ))}
            </div>
          </LayoutGroup>
        )}
      </ToggleScene>
      <ExitScene />
      <ToggleScene name="heat" label="Custom property fill">
        {(active) => (
          <motion.div
            data-motion
            className="heat tile"
            initial={false}
            animate={{ "--heat": active ? 84 : 16 }}
            transition={ENVELOPE}
          >
            Fill
          </motion.div>
        )}
      </ToggleScene>
      <ToggleScene name="bar" label="Bar position and width">
        {(active) => (
          <div className="track">
            <motion.div
              data-motion
              className="bar"
              initial={false}
              animate={{ left: active ? 100 : 16, width: active ? 132 : 52 }}
              transition={ENVELOPE}
            />
          </div>
        )}
      </ToggleScene>
      <ToggleScene name="stagger" label="Staggered group">
        {(active) => (
          <div className="track" key={String(active)}>
            {STAGGER.starts.map((delay, index) => (
              <motion.div
                key={delay}
                data-motion
                data-sample={`step-${String(index + 1)}`}
                className="tile"
                initial={active ? { opacity: 0 } : false}
                animate={{ opacity: 1 }}
                transition={{ ...STAGGER.fade, delay }}
              >
                Item {index + 1}
              </motion.div>
            ))}
          </div>
        )}
      </ToggleScene>
      <Scene name="disclosure" label="Animate UI Disclosure">
        <Disclosure>
          <Button slot="trigger" data-trigger>
            Toggle Disclosure
          </Button>
          <DisclosurePanel data-motion data-sample="panel" transition={ENVELOPE}>
            <p>Findable Disclosure content</p>
          </DisclosurePanel>
        </Disclosure>
      </Scene>
      <Scene name="static" label="Static control">
        <button data-trigger type="button">
          Check static control
        </button>
        <p data-static className="tile">
          Static content
        </p>
      </Scene>
    </main>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing motion probe root");
createRoot(root).render(
  <MotionConfig reducedMotion={reduced ? "always" : "user"}>
    <Matrix />
  </MotionConfig>,
);
