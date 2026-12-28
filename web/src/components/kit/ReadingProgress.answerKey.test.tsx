import { cleanup, render, screen } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import type { ComponentType, ReactNode } from "react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "@/pages/connected/publishedReport";
import { ReportEvidence } from "@/pages/connected/report/Evidence";
import { Modules } from "@/pages/connected/report/Modules";
import { section, text } from "@/pages/connected/report/fixtures/blocks";
import { buildReportView } from "@/pages/connected/reportView";
import { MotionRoot } from "@/motion/MotionRoot";

const mark = '[data-motion="mark"]';
const planned = import.meta.glob<{ ReadingProgress: ComponentType }>("./ReadingProgress.tsx", {
  eager: true,
});

function readingProgress() {
  const component = planned["./ReadingProgress.tsx"]?.ReadingProgress;
  if (!component) throw new Error("Missing ReadingProgress export from ./ReadingProgress.tsx");
  return component;
}

const output = (module: string, digestDigit: string): OutputEntry["output"] => ({
  id: `s15/${module}.md`,
  module,
  label: "Assessment",
  href: "",
  sha256: digestDigit.repeat(64),
});
const financials = output("CP-1", "a");
const credit = output("CP-2", "b");
const run: PublishedRun = {
  folder: "s15",
  issuer: "Reading progress fixture",
  title: "Credit assessment",
  period: "FY2025",
  asOf: "2025-12-31",
  pathway: null,
  modules: {
    [financials.module]: { outputs: [financials.id], default: financials.id },
    [credit.module]: { outputs: [credit.id], default: credit.id },
  },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: { hashes: [], instructions: [], calls: [], cap: null },
  },
};
const snapshot: Snapshot = {
  catalogue: { real: [] },
  chips: {},
  workspace: {
    runs: { [run.folder]: run },
    outputs: { [financials.id]: financials, [credit.id]: credit },
    handoffs: {
      [financials.sha256]: [
        section("Findings", 2, 1),
        section("Bottom line", 3, 2, [text(3, "Operating cash flow covers interest.")]),
      ],
      [credit.sha256]: [
        section("Findings", 2, 1),
        section("Bottom line", 3, 2, [text(3, "Access to refinancing drives the assessment.")]),
        section("Sector outlook", 3, 4, [text(5, "High rates constrain refinancing.")]),
      ],
    },
    models: [],
  },
};
const view = buildReportView(snapshot, run.folder, run);

afterEach(cleanup);

function withAnimations(assertResult: () => void) {
  const previous = MotionGlobalConfig.skipAnimations;
  MotionGlobalConfig.skipAnimations = false;
  try {
    assertResult();
  } finally {
    cleanup();
    MotionGlobalConfig.skipAnimations = previous;
  }
}

function expectOneBar(content: ReactNode, region?: string) {
  const { container } = render(<MotionRoot>{content}</MotionRoot>);
  if (region) expect(screen.getByRole("region", { name: region })).toBeVisible();
  const indicators = container.querySelectorAll(mark);
  expect(indicators).toHaveLength(1);
  expect(indicators[0]).toHaveAttribute("aria-hidden", "true");
  expect(indicators[0]).toHaveClass("pointer-events-none", "print:hidden");
}

it("draws nothing when the global animation skip flag is on", () => {
  const ReadingProgress = readingProgress();
  expect(MotionGlobalConfig.skipAnimations).toBe(true);
  const { container } = render(
    <MotionRoot>
      <ReadingProgress />
    </MotionRoot>,
  );
  expect(container).toBeEmptyDOMElement();
});

it("draws nothing when MotionConfig requires reduced motion with the global skip flag off", () => {
  const ReadingProgress = readingProgress();
  withAnimations(() => {
    const { container } = render(
      <MotionConfig reducedMotion="always">
        <ReadingProgress />
      </MotionConfig>,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

it("draws one decorative, print-hidden indicator with motion enabled", () => {
  const ReadingProgress = readingProgress();
  withAnimations(() => {
    expectOneBar(<ReadingProgress />);
  });
});

it("mounts one bar on Report Evidence", () => {
  withAnimations(() => {
    expectOneBar(
      <ReportEvidence snapshot={snapshot} run={run} entries={view.entries} mode="synthetic" />,
    );
  });
});

it.each([
  ["fixed-slot", financials.module, "Financial foundation"],
  ["non-fixed-slot", credit.module, "Fundamental credit"],
])("mounts one bar on a %s Modules page", (_kind, module, name) => {
  withAnimations(() => {
    expectOneBar(<Modules snapshot={snapshot} run={run} view={view} module={module} />, name);
  });
});
