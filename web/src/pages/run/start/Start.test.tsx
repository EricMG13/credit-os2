import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { fixture, show, showFixture } from "../test-helpers";

afterEach(() => {
  cleanup();
});

const SUBMIT = "Submit run";

describe("Start (frame 06)", () => {
  beforeEach(() => {
    showFixture("/run/start/start");
  });

  it("draws the heading, the sentence and the recap", () => {
    expect(screen.getByRole("heading", { level: 2, name: "Start" })).toBeVisible();
    expect(
      screen.getByText("Everything is ready. Review the recap below before starting the run."),
    ).toBeVisible();
    const expected: [string, string][] = [
      ["Issuer", "TransDigm Group Incorporated"],
      ["Purpose", "Full credit review, 13 modules"],
      ["Documents", "4, approved today at 14:36"],
      ["More context", "No note added"],
    ];
    for (const [label, value] of expected) {
      const term = screen.getAllByText(label).find((el) => el.tagName === "DT");
      expect(term?.parentElement).toHaveTextContent(`${label}${value}`);
    }
  });

  it("omits paid-amount and spending-cap prose from Start", () => {
    expect(screen.queryByRole("heading", { name: "Submit starts a paid run" })).toBeNull();
    const startCard = screen.getByRole("heading", { level: 2, name: "Start" }).closest(".shadow-1");
    expect(startCard).not.toBeNull();
    expect(startCard).not.toHaveTextContent(/USD|spends money|spends nothing/i);
  });

  it("draws Submit as the one button with the exact label and no Next link", () => {
    expect(screen.getByRole("button", { name: SUBMIT })).toBeEnabled();
    expect(screen.queryByRole("link", { name: SUBMIT })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens a dialog named by its title, with the text and both buttons", () => {
    fireEvent.click(screen.getByRole("button", { name: SUBMIT }));
    const dialog = screen.getByRole("dialog", { name: "Start a paid run?" });
    expect(
      within(dialog).getByText(
        "This run stops when it reaches its run limit. Once it starts, what it has spent cannot be taken back.",
      ),
    ).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeEnabled();
    expect(within(dialog).getByRole("button", { name: "Start run" })).toBeEnabled();
  });

  it("stacks the two dialog buttons in one column at the plain md size (probe: label must fit)", () => {
    fireEvent.click(screen.getByRole("button", { name: SUBMIT }));
    const dialog = screen.getByRole("dialog");
    const cancel = within(dialog).getByRole("button", { name: "Cancel" });
    const start = within(dialog).getByRole("button", { name: "Start run" });
    const actions = start.parentElement;
    expect(actions).toBe(cancel.parentElement);
    expect(actions).toHaveClass("flex-col");
    expect(actions).not.toHaveClass("grid-cols-2");
    for (const b of [cancel, start]) {
      expect(b).toHaveClass("px-3.5"); // kit md; lg is px-4 text-md
      expect(b).not.toHaveClass("text-md");
    }
  });

  it("closes on Escape and returns focus to Submit", async () => {
    const submit = screen.getByRole("button", { name: SUBMIT });
    act(() => {
      submit.focus(); // a real press focuses the button first
    });
    fireEvent.click(submit);
    const dialog = screen.getByRole("dialog");
    fireEvent.keyDown(dialog, { key: "Escape" });
    act(() => {
      fireEvent.keyUp(dialog, { key: "Escape" });
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => {
      expect(submit).toHaveFocus();
    });
  });

  it("closes on Cancel, returns focus to Submit and does not navigate", async () => {
    const submit = screen.getByRole("button", { name: SUBMIT });
    act(() => {
      submit.focus(); // a real press focuses the button first
    });
    fireEvent.click(submit);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => {
      expect(submit).toHaveFocus();
    });
    expect(window.location.hash).toBe("#/run/start/start");
  });

  it("navigates to the started draft on confirm", () => {
    fireEvent.click(screen.getByRole("button", { name: SUBMIT }));
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(window.location.hash).toBe("#/run/start/started");
  });

  it("draws Previous as before", () => {
    expect(screen.getByRole("link", { name: "Previous" })).toHaveAttribute(
      "href",
      "#/run/start/context",
    );
    expect(screen.getByText("Step 5 of 5")).toBeVisible();
  });
});

describe("Run started (frame 08)", () => {
  beforeEach(() => {
    showFixture("/run/start/started");
  });

  it("draws the alert with its title and text without cap text", () => {
    const alert = screen.getByRole("status");
    expect(within(alert).getByText("Run started")).toBeVisible();
    expect(
      within(alert).getByText(
        "13 modules will read 4 documents for a full credit review of TransDigm Group.",
      ),
    ).toBeVisible();
    expect(alert).not.toHaveTextContent(/USD|Spending stops|nothing was spent/i);
  });

  it("names the run started once, in the alert, with no hidden heading", () => {
    expect(screen.getAllByText("Run started")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "Run started" })).toBeNull();
  });

  it("draws Back to the library in the grey secondary link colour", () => {
    const link = screen.getByRole("link", { name: "Back to the library" });
    expect(link).toHaveClass("text-text-tertiary");
    expect(link).not.toHaveClass("text-brand-secondary");
  });

  it("omits the cap bar and keeps the two links", () => {
    const alert = screen.getByRole("status");
    expect(within(alert).queryByRole("progressbar")).toBeNull();
    expect(within(alert).getByRole("link", { name: "Watch run activity" })).toHaveAttribute(
      "href",
      "#/run/activity/running",
    );
    expect(within(alert).getByRole("link", { name: "Back to the library" })).toHaveAttribute(
      "href",
      "#/",
    );
  });

  it("says a live run can be closed", () => {
    expect(
      screen.getByText(
        "In a live run you can close this page: the run carries on, and its library appears under TransDigm Group when it finishes.",
      ),
    ).toBeVisible();
  });

  it("has no Previous, Submit or next control and no dialog", () => {
    expect(screen.queryByText("Previous")).toBeNull();
    expect(screen.queryByRole("button", { name: SUBMIT })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.tsx?$/.test(name) && !/\.test\./.test(name) ? [p] : [];
  });
}

describe("the run pages reach no service, storage or timer", () => {
  it("names none in any non-test source file", () => {
    const files = sources(path.join(import.meta.dirname, ".."));
    expect(files.length).toBeGreaterThan(5);
    const banned =
      /\b(fetch|XMLHttpRequest|localStorage|sessionStorage|setTimeout|setInterval|requestAnimationFrame|requestIdleCallback|sendBeacon|indexedDB|WebSocket|EventSource)\b/;
    for (const f of files) {
      const text = readFileSync(f, "utf8");
      expect([f, banned.exec(text)?.[0]]).toEqual([f, undefined]);
      expect([f, /document\.cookie/.exec(text)?.[0]]).toEqual([f, undefined]);
    }
  });
});

describe("Start with a blocked draft", () => {
  it("disables Submit, shows the reason and describes Submit with it; the dialog cannot open", () => {
    const slice = structuredClone(fixture.slice) as { drafts: Record<string, unknown>[] };
    const d = slice.drafts.find((x) => x.id === "start") as Record<string, unknown>;
    d.next = null;
    d.nextBlocked = "The spending cap is used up.";
    show("/run/start/start", slice);
    const submit = screen.getByRole("button", { name: SUBMIT });
    expect(submit).toBeDisabled();
    const reason = screen.getByText("The spending cap is used up.");
    expect(submit.getAttribute("aria-describedby")).toBe(reason.id);
    fireEvent.click(submit);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
