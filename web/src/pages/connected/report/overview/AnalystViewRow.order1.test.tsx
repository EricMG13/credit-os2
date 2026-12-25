import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as IqApi from "../../iq/api";
import type {
  Comparison,
  FollowerRecommendation,
  InputsReply,
  LeadingBlock,
  PublishedRecommendation,
  WithdrawnInput,
} from "../../iq/api";
import { AnalystViewRow } from "./AnalystViewRow";

const iq = vi.hoisted((): { enabled: boolean | undefined } => ({ enabled: true }));
vi.mock("../../iq/api", async (original) => ({
  ...(await original<typeof IqApi>()),
  useIqInputs: () => iq.enabled,
}));

const A = { name: "Analyst A", initials: "AA" };
const B = { name: "Analyst B", initials: "AB" };
const ADMIN = { name: "Desk Admin", initials: "DA" };
const AT = "2025-10-02T11:00:00+00:00";
const cmpDiff = (analyst: string, modelValue: string, word: string): Comparison => ({
  kind: "differs",
  analyst,
  modelValue,
  text: `Differs from the model: analyst ${word}, model ${modelValue}`,
  computed: true,
});
const DIFF = cmpDiff("UW", "Core Hold", "Underweight");
const DIFF_S2 = cmpDiff("OW", "Starter Position", "Overweight");
const NONE: Comparison = { kind: "none", text: "No model call to compare" };
const AGREE: Comparison = {
  kind: "agrees",
  direction: "MW",
  text: "Agrees with the model: Market weight",
  computed: true,
};
const rec = (
  grade = "Modest UW",
  runAsOf: string | null = "2025-09-30",
  runAvailable = true,
): PublishedRecommendation => ({
  id: 10,
  rev: 1,
  author: B,
  committedAt: AT,
  mine: false,
  runAsOf,
  runAvailable,
  onThisRun: true,
  grade,
});
const fol = (
  id: number,
  label: string,
  runAsOf: string | null = "2025-09-30",
  runAvailable = true,
  committedAt = "2025-10-02T09:00:00+00:00",
): FollowerRecommendation => ({
  ...rec("Modest UW", runAsOf, runAvailable),
  id,
  author: A,
  committedAt,
  agrees: false,
  label,
});
const lead = (
  leader: PublishedRecommendation | null = rec(),
  comparison: Comparison | null = DIFF,
  followers: FollowerRecommendation[] = [],
  withdrawn: WithdrawnInput[] = [],
): LeadingBlock => ({ leader, comparison, followers, withdrawn });
const reply = (leading: LeadingBlock | null, over: Partial<InputsReply> = {}): InputsReply => ({
  run: { folder: "P2", asOf: "2025-09-30", latest: true },
  canWrite: true,
  canNote: true,
  notes: [],
  withdrawn: [],
  reviewed: [],
  leading,
  ...over,
});
function serve(body: InputsReply, profile = "analyst") {
  const me = { account: { id: 1, display_name: "Z", profile_type: profile } };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => Promise.resolve(Response.json(url === "/auth/me" ? me : body))),
  );
}
beforeEach(() => {
  iq.enabled = true;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AnalystViewRow Order 1 leading section", () => {
  it("renders leader above notes with grade, author, date, and run line", async () => {
    const note = {
      ...rec("MW"),
      id: 7,
      rev: 2,
      author: A,
      committedAt: "2025-10-01T09:00:00+00:00",
      text: "Channel check note",
      figuresUnchecked: false,
    };
    serve(reply(lead(), { notes: [note] }));
    render(<AnalystViewRow folder="P2" />);
    const gradeEl = await screen.findByText("Modest UW");
    expect(gradeEl).toHaveClass("border-border-control", "bg-surface-inverse");
    const noteEl = screen.getByText("Channel check note");
    expect(screen.getByText("Analyst B")).toBeVisible();
    expect(screen.getByText("2 October 2025")).toBeVisible();
    expect(screen.getAllByText("written on the run of 30 September 2025")).toHaveLength(2);
    expect(gradeEl.compareDocumentPosition(noteEl) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0);
  });

  const worked: [string, string, Comparison, boolean, boolean][] = [
    ["Modest UW vs Core Hold", "Modest UW", DIFF, true, true],
    ["Modest UW vs Watchlist", "Modest UW", NONE, false, false],
    ["Modest OW vs Starter Position", "Modest OW", DIFF_S2, true, true],
    ["MW vs Starter Position", "MW", AGREE, false, true],
  ];
  it.each(worked)("worked example: %s", async (_name, grade, comparison, tri, computed) => {
    serve(reply(lead(rec(grade), comparison)));
    render(<AnalystViewRow folder="P2" />);
    const region = screen.getByRole("region", { name: "Analyst view" });
    expect(await screen.findByText(comparison.text)).toBeVisible();
    if (computed) expect(screen.getByText("computed")).toBeVisible();
    else expect(screen.queryByText("computed")).not.toBeInTheDocument();
    expect(region.querySelector('[data-shape="triangle"]') !== null).toBe(tri);
  });

  it("lists followers in server order, handles missing/null runAsOf, and keeps empty", async () => {
    const f1 = fol(21, "Differs: Modest UW, Analyst A", "2025-03-31", false);
    const f2 = fol(22, "Agrees: Modest OW, Analyst B", null, true, "2025-10-03T14:00:00+00:00");
    serve(reply(lead(rec("Modest UW", null), DIFF, [f1, f2])));
    render(<AnalystViewRow folder="P2" />);
    expect(await screen.findByText("run no longer available (31 March 2025)")).toBeVisible();
    expect(screen.queryByText(/written on the run of/)).not.toBeInTheDocument();
    const items = screen.getAllByRole("listitem");
    expect(items.map((el) => el.textContent)).toEqual([
      expect.stringContaining("Differs: Modest UW, Analyst A"),
      expect.stringContaining("Agrees: Modest OW, Analyst B"),
    ]);
    for (const empty of [null, lead(null, null, [], [])]) {
      cleanup();
      serve(reply(empty));
      render(<AnalystViewRow folder="P2" />);
      expect(await screen.findByText("No analyst has commented yet")).toBeVisible();
    }
  });

  it("hides withdrawn grade/text (M6) and keeps reader read-only", async () => {
    const w: WithdrawnInput = {
      id: 30,
      author: A,
      committedAt: AT,
      withdrawnBy: ADMIN,
      withdrawnAt: "2025-10-02T13:00:00+00:00",
      reason: "superseded",
    };
    serve(reply(lead(null, null, [], [w])));
    render(<AnalystViewRow folder="P2" />);
    expect(await screen.findByText("superseded")).toBeVisible();
    expect(screen.getByText(/Desk Admin/)).toBeVisible();
    expect(screen.queryByText("No analyst has commented yet")).not.toBeInTheDocument();
    expect(screen.queryByText(/Strong|Modest|MW|OW|UW/)).not.toBeInTheDocument();

    cleanup();
    const followers = [fol(11, "Differs: Modest UW, Analyst A")];
    serve(reply(lead(rec(), DIFF, followers, [w]), { canWrite: false, canNote: false }), "reader");
    render(<AnalystViewRow folder="P2" />);
    expect(await screen.findByText("Modest UW")).toBeVisible();
    expect(screen.getByText("Differs: Modest UW, Analyst A")).toBeVisible();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });
});
