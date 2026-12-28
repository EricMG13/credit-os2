// Settings, AI (mock frames 7, 8 and 9, updated for no UI prices/spend bars and non-monetary
// statusNote); the toggles' reason is decision 0006 ruling 21.
import { screen } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { show, page } from "./test-helpers";

const switches = () => page().getAllByRole("switch");
const REASON = "The switches show the state of each part. They cannot be changed here.";
/** The sentence this section used to draw in every state; it is false once enabled. */
const OLD_CAP_CLAIM = "AI parts stay off until the owner sets a cap.";
const PARTS = ["AI line on stories", "Signal strength", "Digests"];
const DAY_FULL_NOTE =
  "Digests have made today's 50 model calls, the most a day allows; the others are written after 00:00 UTC.";
const INVALID_NOTE =
  "2 stories this month had AI output that failed its check and show no AI line.";
const CAPPED_TEXT =
  "Stories arrive with no AI line and no signal strength, and digests are paused until 1 December. Only the owner can adjust the limit.";

/** A copy of the fixture whose scene `id` has settings.ai fields replaced. */
function withAi(id: string, patch: Record<string, unknown>): unknown {
  const copy = structuredClone(fixture.slice);
  const scene = copy.scenes.find((s) => s.id === id);
  if (scene === undefined) throw new Error("the fixture holds the scene");
  Object.assign(scene.snapshot.settings.ai, patch);
  return copy;
}

describe("AI settings with AI on (frame 7)", () => {
  it("draws heading, intro, statusNote, and disabled switches without a spend bar", () => {
    const statusNote = `${DAY_FULL_NOTE} ${INVALID_NOTE}`;
    const { container } = show(
      "/signal/ai-on/settings/ai",
      withAi("ai-on", { spend: null, statusNote }),
    );
    expect(page().getByRole("heading", { level: 2, name: "AI" })).toBeTruthy();
    expect(page().queryByRole("heading", { level: 2, name: "AI and cost" })).toBeNull();
    expect(
      page().getByText(
        "Opening or refreshing a page never calls a model. These parts do, when a story arrives or a digest is due.",
      ),
    ).toBeTruthy();
    const note = page().getByText(statusNote);
    expect(note).toBeTruthy();
    expect(note.className).toContain("text-text-secondary");
    expect(page().queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(/USD|Spend in|Monthly Signal AI|cap resets|n\.a\./i);
    expect(page().queryByRole("alert")).toBeNull();
    expect(page().queryByRole("status")).toBeNull();
    expect(switches().map((s) => (s as HTMLInputElement).checked)).toEqual([true, true, true]);
    expect(
      page().getByText("Scheduled briefs. A digest with nothing to report makes no call."),
    ).toBeTruthy();
  });

  it("suppresses any spend block or USD text even if a fixture carries spend data", () => {
    const { container } = show("/signal/ai-on/settings/ai");
    expect(page().queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(/USD|Spend in|Monthly Signal AI|cap resets|n\.a\./i);
  });
});

describe("AI settings with AI off (frame 8)", () => {
  it("draws the info alert with non-monetary notice, zero spend bar and every switch off", () => {
    const { container } = show(
      "/signal/main/settings/ai",
      withAi("main", {
        spend: null,
        statusNote: null,
        notice: {
          title: "AI is off",
          text: "Stories arrive with no AI line and no signal strength, and digests are paused.",
        },
      }),
    );
    expect(page().getByText("Opening or refreshing a page never calls a model.")).toBeTruthy();
    const alert = page().getByRole("status");
    expect(alert).toHaveTextContent("AI is off");
    expect(alert).toHaveTextContent(
      "Stories arrive with no AI line and no signal strength, and digests are paused.",
    );
    expect(alert).not.toHaveTextContent(/spent|USD/i);
    expect(page().queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(/USD|Spend in|Monthly Signal AI|cap resets|n\.a\./i);
    expect(switches().map((s) => (s as HTMLInputElement).checked)).toEqual([false, false, false]);
    expect(page().getByText("Scheduled briefs.")).toBeTruthy();
  });
});

describe("AI settings at its monthly limit (frame 9)", () => {
  it("draws warning alert for resume date, disabled switches, and no spend bar", () => {
    const { container } = show(
      "/signal/ai-capped/settings/ai",
      withAi("ai-capped", {
        spend: null,
        statusNote: INVALID_NOTE,
        notice: {
          title: "AI has reached its monthly limit for November",
          text: CAPPED_TEXT,
        },
      }),
    );
    const alert = page().getByRole("alert");
    expect(alert).toHaveTextContent("AI has reached its monthly limit for November");
    expect(alert).toHaveTextContent(CAPPED_TEXT);
    expect(page().getByText(INVALID_NOTE)).toBeTruthy();
    expect(page().queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(/USD|Spend in|Monthly Signal AI|n\.a\./i);
    expect(switches().map((s) => (s as HTMLInputElement).checked)).toEqual([true, true, true]);
  });
});

describe("the AI parts' switches", () => {
  it.each(["main", "ai-on", "ai-capped"])(
    "are present and disabled in %s, named by their parts, tied to the reason in view",
    (scene) => {
      show(`/signal/${scene}/settings/ai`);
      const reason = page().getByText(REASON);
      expect(page().queryByText(OLD_CAP_CLAIM)).toBeNull();
      expect(switches()).toHaveLength(3);
      for (const [i, one] of switches().entries()) {
        expect(one).toBeDisabled();
        expect(one).toHaveAccessibleName(PARTS[i] ?? "");
        expect(one.getAttribute("aria-describedby")).toContain(reason.id);
      }
    },
  );

  it("draws no switch and no reason when a scene lists no parts", () => {
    show("/signal/no-topics/settings/ai");
    expect(page().queryByRole("switch")).toBeNull();
    expect(page().queryByText(REASON)).toBeNull();
    expect(page().queryByRole("progressbar")).toBeNull();
    expect(page().getByRole("status")).toHaveTextContent("AI is off");
  });
});

describe("AI settings slice validation", () => {
  it("refuses a malformed statusNote with its path", () => {
    show("/signal/main/settings/ai", withAi("main", { statusNote: 42 }));
    expect(
      screen.getByText("scenes[0].snapshot.settings.ai.statusNote: expected a string or null"),
    ).toBeInTheDocument();
  });

  it("refuses a malformed spend position with its path", () => {
    show(
      "/signal/main/settings/ai",
      withAi("main", { spend: { title: "t", label: "l", note: null, position: 2 } }),
    );
    expect(
      screen.getByText(
        "scenes[0].snapshot.settings.ai.spend.position: expected a number from 0 to 1",
      ),
    ).toBeInTheDocument();
  });
});

describe("AI settings for a reader", () => {
  it("says the section is for writers", () => {
    show("/signal/reader/settings/ai");
    expect(page().getByText("This section is for writers")).toBeTruthy();
    expect(page().queryByRole("switch")).toBeNull();
    expect(page().queryByRole("progressbar")).toBeNull();
  });
});

describe("U21-15 AI settings at its cap", () => {
  it("U21-15 says on the Digests part itself that digests are paused", () => {
    show("/signal/ai-capped/settings/ai");
    const digests = page().getByRole("switch", { name: "Digests" });
    expect(digests).toBeDisabled();
    const part = digests.closest("li");
    if (part === null) throw new Error("the Digests switch sits in its part's list item");
    // The fixture's own notice: "digests are paused until 1 December". The switch alone still reads on.
    expect(part).toHaveTextContent("paused until 1 December");
  });
});
