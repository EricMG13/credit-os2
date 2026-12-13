import { DisclosurePanel } from "@animate-ui/react/primitives/react-aria/disclosure";
import { AnimatePresence, LayoutGroup, motion, useIsPresent } from "motion/react";
import { useState } from "react";
import type { ReactNode } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { Button, Disclosure } from "react-aria-components";
import { MotionRoot } from "../MotionRoot";
import { mountInitial } from "../mountInitial";
import { ENVELOPE, SPRING, STAGGER, staggerDelay } from "../tokens";
import "virtual:motion-probe.css";

function Scene({
  name,
  label,
  state,
  children,
}: {
  name: string;
  label: string;
  state: string;
  children: ReactNode;
}) {
  return (
    <section data-scene={name} data-scene-state={state} aria-labelledby={`scene-${name}`}>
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
    <Scene name={name} label={label} state={active ? "on" : "off"}>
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
      initial={false}
      animate={{ opacity: 1 }}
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
                initial={mountInitial({ opacity: 0, x: 40, clipPath: "inset(0% 70% 0% 0%)" })}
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
              initial={mountInitial({ opacity: 0.2 })}
              animate={{ opacity: 1 }}
              transition={ENVELOPE}
            />
          )}
        </div>
      )}
    </ToggleScene>
  );
}

function DisclosureScene() {
  const [open, setOpen] = useState(false);
  return (
    <Scene name="disclosure" label="Animate UI Disclosure" state={open ? "open" : "closed"}>
      <Disclosure isExpanded={open} onExpandedChange={setOpen}>
        <Button slot="trigger" data-trigger>
          Toggle Disclosure
        </Button>
        <DisclosurePanel data-motion data-sample="panel" transition={ENVELOPE}>
          <p>Findable Disclosure content</p>
        </DisclosurePanel>
      </Disclosure>
    </Scene>
  );
}

function Matrix() {
  const [checked, setChecked] = useState(false);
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
            <motion.div layout data-motion data-sample="tile" className="tile" transition={SPRING}>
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
                      data-sample="underline"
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
            data-sample="heat tile"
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
              data-sample="bar"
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
            {[1, 2, 3, 4].map((item, index) => (
              <motion.div
                key={item}
                data-motion
                data-sample={`step-${String(item)}`}
                className="tile"
                initial={mountInitial(active && { opacity: 0 })}
                animate={{ opacity: 1 }}
                transition={{ ...STAGGER.fade, delay: staggerDelay(index) }}
              >
                Item {item}
              </motion.div>
            ))}
          </div>
        )}
      </ToggleScene>
      <DisclosureScene />
      <Scene name="static" label="Static control" state={checked ? "checked" : "unchecked"}>
        <button
          data-trigger
          type="button"
          onClick={() => {
            setChecked(!checked);
          }}
        >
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
  <MotionRoot>
    <Matrix />
  </MotionRoot>,
);
