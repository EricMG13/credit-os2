/**
 * Answer key: IQ spec sections 6.3, 6.4 and 7 (S0-1, S0-2, S0-4, S0-7, S0-8, S0-16, S0-22, S0-28).
 * Marks replies are written by hand from the spec's rows; nothing here computes a mark.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getMarks, useIqInputs } from "./iq/api";
import type { IssuerMark, MarksReply, RunMark } from "./iq/api";
import { ReportLibrary } from "./LibraryIndex";

vi.mock("./iq/api", () => ({ getMarks: vi.fn(), useIqInputs: vi.fn() }));

type Spec = { folder: string; issuer: string; period: string; date: string; pathway?: string };
const FULL = "full_credit_assessment";
const SEPTEMBER = "2025-09-30";
const SPECS: Spec[] = [
  { folder: "P1", issuer: "Example P", period: "PA1", date: "2025-06-30" },
  { folder: "P2", issuer: "Example P", period: "PA2", date: SEPTEMBER },
  { folder: "Q1", issuer: "Example Q", period: "QA1", date: SEPTEMBER },
  { folder: "N1", issuer: "Example N", period: "NA1", date: SEPTEMBER },
  { folder: "U1", issuer: "Example U", period: "UA1", date: SEPTEMBER },
  { folder: "M1", issuer: "Example M", period: "MA1", date: "2025-06-30" },
  { folder: "M2", issuer: "Example M", period: "MA2", date: SEPTEMBER },
];
const SAME_DAY: Spec[] = [
  { folder: "P2", issuer: "Example P", period: "PA2", date: SEPTEMBER },
  { folder: "P3", issuer: "Example P", period: "PA3", date: SEPTEMBER },
];
const OLDER_DRAWN: Spec[] = [
  { folder: "W1", issuer: "Example W", period: "WA1", date: SEPTEMBER },
  {
    folder: "W2",
    issuer: "Example W",
    period: "WA2",
    date: "2025-06-30",
    pathway: "lite_credit_assessment",
  },
];

function library(specs: Spec[]) {
  return {
    catalogue: {
      real: specs.map((s) => ({
        id: s.folder,
        name: s.issuer,
        issuer: s.issuer,
        title: "Assessment",
        date: s.date,
        period: s.period,
        metrics: {},
      })),
    },
    workspace: {
      runs: Object.fromEntries(
        specs.map((s, at) => [
          s.folder,
          {
            folder: s.folder,
            issuerKey: s.issuer,
            pathway: s.pathway ?? FULL,
            publicationVerified: true,
            publishedAt: `2025-10-02T0${String(at)}:00:00Z`,
          },
        ]),
      ),
    },
    rv: { desk: "not configured", issuers: {} },
  };
}

const NOBODY = { kind: null, initials: null, name: null, dashed: false, others: 0 } as const;
const A = { initials: "AA", name: "Analyst A" } as const;
const B = { initials: "AB", name: "Analyst B" } as const;
const runMark = (latestRun: string, mark: Partial<RunMark> = {}): RunMark => ({
  ...NOBODY,
  latestRun,
  ...mark,
});
const issuerMark = (mark: Partial<IssuerMark> = {}): IssuerMark => ({
  ...NOBODY,
  has: false,
  needs: true,
  ...mark,
});
const reviewed = (who: typeof A | typeof B) => ({ kind: "reviewed" as const, ...who });
const note = (who: typeof A | typeof B) => ({ kind: "note" as const, ...who });

/** S0-1: nothing written. Each issuer's latest run is the newest in `SPECS`. */
const BASE: MarksReply = {
  issuers: {
    P2: issuerMark(),
    Q1: issuerMark(),
    N1: issuerMark(),
    U1: issuerMark(),
    M2: issuerMark(),
  },
  runs: {
    P1: runMark("P2"),
    P2: runMark("P2"),
    Q1: runMark("Q1"),
    N1: runMark("N1"),
    U1: runMark("U1"),
    M1: runMark("M2"),
    M2: runMark("M2"),
  },
};
const withMarks = (change: {
  issuers?: Record<string, IssuerMark>;
  runs?: Record<string, RunMark>;
}): MarksReply => ({
  issuers: { ...BASE.issuers, ...change.issuers },
  runs: { ...BASE.runs, ...change.runs },
});

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(800);
  vi.mocked(useIqInputs).mockReturnValue(true);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

async function open(marks: MarksReply | Error, specs: Spec[] = SPECS, query = "") {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(library(specs)))),
  );
  if (marks instanceof Error) vi.mocked(getMarks).mockRejectedValue(marks);
  else vi.mocked(getMarks).mockResolvedValue(marks);
  window.history.replaceState(null, "", `/${query}`);
  render(<ReportLibrary />);
  // A filtered table may hold no row; the field appears together with the marks.
  if (marks instanceof Error || vi.mocked(useIqInputs)() !== true) {
    await screen.findAllByRole("rowheader");
  } else {
    await screen.findByRole("button", { name: /Analyst view/u });
  }
}

const issuerCell = (name: string) => {
  const cell = screen.getAllByRole("rowheader").find((held) => held.textContent.includes(name));
  if (!cell) throw new Error(`${name} is not drawn`);
  return cell;
};
const drawn = (name: string) =>
  screen.queryAllByRole("rowheader").some((held) => held.textContent.includes(name));
const badges = (within: Element) => [...within.querySelectorAll<HTMLElement>("[data-outline]")];
const one = (within: Element) => {
  const [first, ...rest] = badges(within);
  if (!first || rest.length > 0) {
    throw new Error(`expected one mark, found ${String(badges(within).length)}`);
  }
  return first;
};
function line(period: string) {
  const held = screen.getAllByRole("listitem").find((item) => item.textContent.includes(period));
  if (!held) throw new Error(`no run line for ${period}`);
  return held;
}
const expand = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name: `Show runs of ${name}` }));
};
const reads = (mark: HTMLElement) => ({
  text: mark.textContent,
  outline: mark.dataset["outline"],
  icon: mark.querySelector("svg") !== null,
});

describe("S0-1: nothing written", () => {
  it("draws no badge on any row or line", async () => {
    await open(BASE);
    expand("Example P");
    expect(document.querySelectorAll("[data-outline]")).toHaveLength(0);
  });
  it("puts P in Needs and not in Has", async () => {
    await open(BASE, SPECS, "?analyst=needs");
    expect(drawn("Example P")).toBe(true);
    cleanup();
    await open(BASE, SPECS, "?analyst=has");
    expect(drawn("Example P")).toBe(false);
  });
});

describe("S0-2: A presses Reviewed on P2", () => {
  const marks = withMarks({
    issuers: { P2: issuerMark({ ...reviewed(A), needs: false }) },
    runs: { P2: runMark("P2", reviewed(A)) },
  });
  it("shows AA, outline, no icon on P's row and P2's line, none on P1's line", async () => {
    await open(marks);
    expect(reads(one(issuerCell("Example P")))).toEqual({
      text: "AA",
      outline: "solid",
      icon: false,
    });
    expand("Example P");
    expect(reads(one(line("PA2")))).toEqual({ text: "AA", outline: "solid", icon: false });
    expect(badges(line("PA1"))).toHaveLength(0);
  });
  it("leaves P out of Needs and out of Has", async () => {
    await open(marks, SPECS, "?analyst=needs");
    expect(drawn("Example P")).toBe(false);
    expect(drawn("Example Q")).toBe(true);
    cleanup();
    await open(marks, SPECS, "?analyst=has");
    expect(drawn("Example P")).toBe(false);
  });
});

describe("S0-4: B adds a public note on P1", () => {
  const marks = withMarks({
    issuers: { P2: issuerMark({ ...note(B), dashed: true, others: 1, has: true, needs: false }) },
    runs: {
      P1: runMark("P2", note(B)),
      P2: runMark("P2", { ...note(B), dashed: true, others: 1 }),
    },
  });
  it("draws P's row dashed with +1 and P1's line solid", async () => {
    await open(marks);
    const row = one(issuerCell("Example P"));
    expect(reads(row)).toEqual({ text: "AB+1", outline: "dashed", icon: true });
    expand("Example P");
    expect(reads(one(line("PA1")))).toEqual({ text: "AB", outline: "solid", icon: true });
    expect(reads(one(line("PA2")))).toEqual({ text: "AB+1", outline: "dashed", icon: true });
  });
  it("puts P in Has", async () => {
    await open(marks, SPECS, "?analyst=has");
    expect(drawn("Example P")).toBe(true);
    expect(drawn("Example Q")).toBe(false);
  });
});

describe("S0-8: A presses Reviewed on private Q1", () => {
  const clicked = withMarks({ runs: { Q1: runMark("Q1", reviewed(A)) } });
  it("draws the mark on Q1's line only, and Q's row never", async () => {
    await open(clicked);
    expect(badges(issuerCell("Example Q"))).toHaveLength(0);
    expand("Example Q");
    expect(reads(one(line("QA1")))).toEqual({ text: "AA", outline: "solid", icon: false });
  });
  it.each([
    ["before the click", BASE],
    ["after the click", clicked],
  ])("keeps Q in Needs and out of Has %s", async (_when, marks) => {
    await open(marks, SPECS, "?analyst=needs");
    expect(drawn("Example Q")).toBe(true);
    cleanup();
    await open(marks, SPECS, "?analyst=has");
    expect(drawn("Example Q")).toBe(false);
  });
});

describe("S0-7: a public note on N1 and a Reviewed mark on private-label U1", () => {
  const marks = withMarks({
    issuers: { N1: issuerMark({ ...note(A), has: true, needs: false }) },
    runs: { N1: runMark("N1", note(A)), U1: runMark("U1", reviewed(A)) },
  });
  it("draws AA with the speech mark on N's row and N1's line, none on U's row", async () => {
    await open(marks);
    expect(reads(one(issuerCell("Example N")))).toEqual({
      text: "AA",
      outline: "solid",
      icon: true,
    });
    expect(badges(issuerCell("Example U"))).toHaveLength(0);
    expand("Example N");
    expand("Example U");
    expect(reads(one(line("NA1"))).icon).toBe(true);
    expect(reads(one(line("UA1")))).toEqual({ text: "AA", outline: "solid", icon: false });
  });
  it("puts N in Has and not in Needs, and U in Needs", async () => {
    await open(marks, SPECS, "?analyst=has");
    expect(drawn("Example N")).toBe(true);
    expect(drawn("Example U")).toBe(false);
    cleanup();
    await open(marks, SPECS, "?analyst=needs");
    expect(drawn("Example N")).toBe(false);
    expect(drawn("Example U")).toBe(true);
  });
});

describe("S0-28: M has a public run M1 and a private latest run M2", () => {
  const clickedByB = withMarks({ runs: { M2: runMark("M2", reviewed(B)) } });
  const noted = withMarks({
    issuers: { M2: issuerMark({ ...note(A), dashed: true, has: true, needs: false }) },
    runs: {
      M1: runMark("M2", note(A)),
      M2: runMark("M2", { ...note(A), dashed: true, others: 1 }),
    },
  });
  it("shows no badge on M's row and B's mark on M2's line before A's note", async () => {
    await open(clickedByB);
    expect(badges(issuerCell("Example M"))).toHaveLength(0);
    expand("Example M");
    expect(reads(one(line("MA2")))).toEqual({ text: "AB", outline: "solid", icon: false });
  });
  it("shows the dashed note, no +1 on the row and +1 on M2's line, after it", async () => {
    await open(noted);
    expect(reads(one(issuerCell("Example M")))).toEqual({
      text: "AA",
      outline: "dashed",
      icon: true,
    });
    expand("Example M");
    expect(reads(one(line("MA2")))).toEqual({ text: "AA+1", outline: "dashed", icon: true });
    expect(reads(one(line("MA1")))).toEqual({ text: "AA", outline: "solid", icon: true });
  });
  it.each([
    ["before any write", BASE, true],
    ["after B's click", clickedByB, true],
    ["after A's note", noted, false],
  ])("has M in Needs %s: %s", async (_when, marks, inNeeds) => {
    await open(marks, SPECS, "?analyst=needs");
    expect(drawn("Example M")).toBe(inNeeds);
    cleanup();
    await open(marks, SPECS, "?analyst=has");
    expect(drawn("Example M")).toBe(!inNeeds);
  });
});

describe("S0-16 and S0-22: the row follows the issuer's latest run, not the first folder", () => {
  const reviewedOnP2 = runMark("P3", reviewed(A));
  it("draws nothing and keeps P in Needs when P3 is latest and P2 was reviewed", async () => {
    const marks: MarksReply = {
      issuers: { P3: issuerMark() },
      runs: { P2: reviewedOnP2, P3: runMark("P3") },
    };
    await open(marks, SAME_DAY, "?analyst=needs");
    expect(badges(issuerCell("Example P"))).toHaveLength(0);
  });
  it("draws AA and takes P out of Needs when P2 is latest", async () => {
    const marks: MarksReply = {
      issuers: { P2: issuerMark({ ...reviewed(A), needs: false }) },
      runs: { P2: runMark("P2", reviewed(A)), P3: runMark("P2") },
    };
    await open(marks, SAME_DAY);
    expect(reads(one(issuerCell("Example P"))).text).toBe("AA");
    cleanup();
    await open(marks, SAME_DAY, "?analyst=needs");
    expect(drawn("Example P")).toBe(false);
  });
  it("draws a note written on the latest run when the drawn run is older", async () => {
    const marks: MarksReply = {
      issuers: { W1: issuerMark({ ...note(B), has: true, needs: false }) },
      runs: { W1: runMark("W1", note(B)), W2: runMark("W1") },
    };
    await open(marks, OLDER_DRAWN, "?pathway=Lite+credit+assessment");
    expect(reads(one(issuerCell("Example W"))).text).toBe("AB");
    cleanup();
    await open(marks, OLDER_DRAWN, "?pathway=Lite+credit+assessment&analyst=has");
    expect(drawn("Example W")).toBe(true);
  });
});

describe("the Analyst view field", () => {
  const options = ["All", "Has analyst view", "Needs analyst view"];
  it("offers All and the two choices, and writes the choice to the address", async () => {
    await open(BASE);
    const field = screen.getByRole("button", { name: /Analyst view/u });
    const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
    fireEvent.pointerDown(field, pointer);
    fireEvent.pointerUp(field, pointer);
    fireEvent.click(field);
    const listed = screen.getAllByRole("option").map((option) => option.textContent.trim());
    expect(listed).toEqual(options);
    fireEvent.click(screen.getByRole("option", { name: "Needs analyst view" }));
    await waitFor(() => {
      expect(new URLSearchParams(window.location.search).get("analyst")).toBe("needs");
    });
  });
  it("restores ?analyst=has from the address", async () => {
    await open(BASE, SPECS, "?analyst=has");
    expect(screen.getByRole("button", { name: /Analyst view/u })).toHaveTextContent(
      "Has analyst view",
    );
  });
  it("reads ?analyst=x as no choice", async () => {
    await open(BASE, SPECS, "?analyst=x");
    expect(screen.getByRole("button", { name: /Analyst view/u })).toHaveTextContent("All");
    expect(drawn("Example P")).toBe(true);
    expect(drawn("Example Q")).toBe(true);
  });
  it("names the choice by its label in the empty state, not by its raw value", async () => {
    await open(BASE, SPECS, "?analyst=has");
    const empty = screen.getByText("No issuers match these filters.").closest('[role="status"]');
    expect(empty).toHaveTextContent("Active filters (Has analyst view) returned 0 of");
    expect(empty).not.toHaveTextContent("analyst view has");
  });
  it("is absent, and reads no marks, when analyst inputs are off", async () => {
    vi.mocked(useIqInputs).mockReturnValue(false);
    await open(BASE, SPECS, "?analyst=has");
    expect(screen.queryByRole("button", { name: /Analyst view/u })).toBeNull();
    expect(getMarks).not.toHaveBeenCalled();
    expect(document.querySelectorAll("[data-outline]")).toHaveLength(0);
    expect(drawn("Example P")).toBe(true);
  });
  it("is absent, with no badge, and logs the failure when the marks cannot be read", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await open(new Error("marks failed"), SPECS, "?analyst=has");
    await waitFor(() => {
      expect(logged).toHaveBeenCalled();
    });
    expect(screen.queryByRole("button", { name: /Analyst view/u })).toBeNull();
    expect(document.querySelectorAll("[data-outline]")).toHaveLength(0);
    expect(drawn("Example P")).toBe(true);
  });
});
