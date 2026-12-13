import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { beforeEach } from "vitest";
import { fixedResizeObserver } from "./pages/connected/report/overview/resize.fixture";

MotionGlobalConfig.skipAnimations = true;
beforeEach(() => {
  MotionGlobalConfig.skipAnimations = true;
});

// Report section links may focus and scroll to a landmark. jsdom has no scrolling layout.
if (!Object.hasOwn(Element.prototype, "scrollIntoView")) {
  Object.defineProperty(Element.prototype, "scrollIntoView", {
    configurable: true,
    writable: true,
    value() {},
  });
}

// jsdom has no layout. A chart's responsive container reads its size from ResizeObserver, so the
// tests give every observed element a fixed size, as a laid-out browser would.
globalThis.ResizeObserver = fixedResizeObserver(600);

// Lazy-split report tab chunks cold-transform on first import() inside Vitest workers, which can
// exceed RTL's 1,000 ms default asyncUtilTimeout; keep the default below Vitest's 5,000 ms test timeout.
configure({ asyncUtilTimeout: 4000 });
