import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import {
  cloneElement,
  createElement,
  isValidElement,
  type ComponentProps,
  type ReactElement,
  type ReactNode,
} from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type * as Recharts from "recharts";
import type { SnapshotPayload } from "../types";
import { EbitdaBridgeChart } from "./EbitdaBridgeChart";
import { makePayload } from "./payload.fixture";
import { TraceContext } from "./TraceButton";

type LabelListProps = ComponentProps<typeof Recharts.LabelList>;
type LabelContentFn = Extract<LabelListProps["content"], (...args: never[]) => unknown>;

const seen = vi.hoisted(() => ({
  labelContent: null as LabelContentFn | null,
}));

vi.mock("recharts", async (orig) => {
  const real = await orig<typeof Recharts>();
  return {
    ...real,
    ResponsiveContainer: ({ children }: { children: ReactElement }) =>
      cloneElement(children as ReactElement<{ width?: number; height?: number }>, {
        width: 640,
        height: 240,
      }),
    LabelList: (props: LabelListProps) => {
      if (typeof props.content === "function") seen.labelContent = props.content;
      return createElement(real.LabelList, props);
    },
  };
});

afterEach(() => {
  cleanup();
  seen.labelContent = null;
});

function negativeBridge(): SnapshotPayload["ebitdaBridge"] {
  return {
    ...makePayload().ebitdaBridge,
    gapReason: null,
    reported: "-40",
    realisedAddBacks: [
      { label: "Restructuring", value: "12.3" },
      { label: "Disposal", value: "-4.5" },
    ],
    adjEbitda: "-32.2",
    unrealisedAddBacks: [],
    unclassifiedAddBacks: [],
    structuringEbitda: "-32.2",
  };
}

function draw(bridge: SnapshotPayload["ebitdaBridge"]) {
  return render(
    <TraceContext.Provider value={{ traceById: {}, onTrace: vi.fn(), mode: "edit" }}>
      <EbitdaBridgeChart bridge={bridge} />
    </TraceContext.Provider>,
  );
}

describe("EbitdaBridgeChart negative labels, guards, and table sign parity (B07-F11)", () => {
  it("places negative bar labels below the bar in SVG and guards non-finite coordinates", () => {
    draw(negativeBridge());
    const region = screen.getByRole("region", { name: /EBITDA bridge/ });
    const barTexts = [...region.querySelectorAll("svg text")].filter(
      (text) => text.closest(".recharts-cartesian-axis") === null,
    );
    const negTotal = barTexts.find((text) => text.textContent.trim() === "-40");
    const posAddBack = barTexts.find((text) => text.textContent.trim() === "+12.3");
    expect(negTotal).toBeDefined();
    expect(posAddBack).toBeDefined();
    // Reported EBITDA (-40) sits below -27.7 in SVG space; placing its label below the bar puts
    // its y coordinate strictly below the +12.3 label and clear of the X-axis line and tick text.
    const negY = Number(negTotal?.getAttribute("y"));
    const xAxis = region.querySelector(".recharts-xAxis");
    const axisY = Number(xAxis?.querySelector(".recharts-cartesian-axis-line")?.getAttribute("y1"));
    // Recharts 3 portals tick labels into .recharts-xAxis-tick-labels outside .recharts-xAxis.
    const tick = region.querySelector(
      ".recharts-xAxis-tick-labels .recharts-cartesian-axis-tick-value",
    );
    expect(tick).not.toBeNull();
    const tickYAttr = tick?.getAttribute("y") ?? "";
    expect(tickYAttr).not.toBe("");
    const tickY = Number(tickYAttr);
    expect(Number.isFinite(tickY)).toBe(true);
    expect(negY).toBeGreaterThan(Number(posAddBack?.getAttribute("y")));
    expect(negY).toBeLessThan(axisY);
    expect(negY).toBeLessThan(tickY - 12);

    const content = seen.labelContent;
    expect(content).not.toBeNull();
    if (!content) return;

    const negEl = content({ index: 0, x: 10, y: 100, width: 40, height: 50 });
    expect(isValidElement<{ y?: number; children?: ReactNode }>(negEl)).toBe(true);
    if (isValidElement<{ y?: number; children?: ReactNode }>(negEl)) {
      expect(negEl.props.y).toBe(164);
      expect(negEl.props.children).toBe("-40");
    }

    const posEl = content({ index: 1, x: 60, y: 100, width: 40 });
    expect(isValidElement<{ y?: number; children?: ReactNode }>(posEl)).toBe(true);
    if (isValidElement<{ y?: number; children?: ReactNode }>(posEl)) {
      expect(posEl.props.y).toBe(96);
      expect(posEl.props.children).toBe("+12.3");
    }

    expect(content({ index: 0, x: undefined, y: 100, width: 40, height: 50 })).toBeNull();
    expect(content({ index: 0, x: 10, y: Number.NaN, width: 40, height: 50 })).toBeNull();
    expect(
      content({ index: 0, x: 10, y: 100, width: Number.POSITIVE_INFINITY, height: 50 }),
    ).toBeNull();
    expect(content({ index: 0, x: 10, y: 100, width: 40, height: undefined })).toBeNull();
  });

  it("shares the Figure barLabel sign convention in the Table view", () => {
    draw(negativeBridge());
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const table = within(screen.getByRole("table", { name: "EBITDA bridge" }));
    expect(table.getByRole("row", { name: "Reported EBITDA -40" })).toBeVisible();
    expect(table.getByRole("row", { name: "Restructuring +12.3" })).toBeVisible();
    expect(table.getByRole("row", { name: "Disposal -4.5" })).toBeVisible();
    expect(table.getByRole("row", { name: "Adj. EBITDA -32.2" })).toBeVisible();
  });
});
