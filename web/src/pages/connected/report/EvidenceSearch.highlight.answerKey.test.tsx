import { render, screen } from "@testing-library/react";
import type * as MotionModule from "motion/react";
import { MotionGlobalConfig, type MotionProps } from "motion/react";
import { createElement } from "react";
import { expect, it, vi } from "vitest";
import { EvidenceSearchResults } from "./EvidenceSearch";
import type { SearchHit } from "./evidenceSearchModel";

const observeSweep = vi.hoisted(() => vi.fn<(props: MotionProps) => void>());

vi.mock("motion/react", async (importOriginal) => {
  const actual = await importOriginal<typeof MotionModule>();
  function observe(tag: "mark" | "span") {
    const Element = actual.motion[tag];
    return function ObservedSweep(props: MotionProps) {
      observeSweep(props);
      return createElement(Element, props);
    };
  }
  const mark = observe("mark");
  const span = observe("span");
  const motion = new Proxy(actual.motion, {
    get(target, tag) {
      if (tag === "mark") return mark;
      if (tag === "span") return span;
      return target[tag as keyof typeof target];
    },
  });
  return { ...actual, motion };
});

const lines: SearchHit[] = [
  { key: "line-4", href: "#line-4", title: "Leverage", detail: "Leverage rose to 5.1x." },
  { key: "line-7", href: "#line-7", title: "Credit", detail: "Cover rose as leverage fell." },
];

it.each([false, true])(
  "preserves mark order and supplies the sweep with skipAnimations=%s",
  (skip) => {
    MotionGlobalConfig.skipAnimations = skip;
    observeSweep.mockClear();
    try {
      render(
        <EvidenceSearchResults
          found={{ lines, gaps: [], sources: [], words: ["rose", "leverage"] }}
        />,
      );
      const hits = screen.getByRole("region", { name: "Handoff lines" });
      const marks = [...hits.querySelectorAll("mark")];
      expect(marks.map((mark) => mark.textContent)).toEqual([
        "Leverage",
        "rose",
        "rose",
        "leverage",
      ]);
      expect(
        marks.map(
          (mark) =>
            Number(mark.matches("[data-motion]")) + mark.querySelectorAll("[data-motion]").length,
        ),
        "every original mark has exactly one S13 sweep element",
      ).toEqual([1, 1, 1, 1]);
      expect(observeSweep.mock.calls).toHaveLength(marks.length);
      for (const [props] of observeSweep.mock.calls) {
        expect(props).toMatchObject({
          initial: skip ? false : { clipPath: "inset(0 100% 0 0)" },
          animate: { clipPath: "inset(0 0% 0 0)" },
          transition: { duration: 0.2, ease: [0.2, 0, 0, 1] },
        });
      }
    } finally {
      MotionGlobalConfig.skipAnimations = true;
    }
  },
);
