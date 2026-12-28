import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { setUpConnectedPage, SNAPSHOT_CONTEXT, standingApart } from "./connectedTesting";
import { chooseControl } from "./testControls";

// The browser checks a step's controls when it is sent. In place of its bubbles the page says what
// is wrong on the field, in its own words, and focuses it; the step is still not sent.

setUpConnectedPage();

const file = new File(["sample input"], "filing.txt", { type: "text/plain" });

function stubFetch() {
  const entries: Record<string, unknown> = {
    "/connected/context": SNAPSHOT_CONTEXT,
    "/api/submissions": { id: "sub-1" },
    "/api/submissions/sub-1/files?name=filing.txt": { name: file.name },
    "/api/submissions/sub-1/reading": {
      documents: [{ source: file.name, kind: "annual_report", period_end: "2026-06-30" }],
      ignored: [],
      error: "",
    },
  };
  const fetchMock = vi.fn((path: string) => {
    if (!Object.hasOwn(entries, path)) throw new Error(`Unexpected request ${path}`);
    return Promise.resolve(Response.json(entries[path]));
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return fetchMock;
}

async function documents({ issuer = "Northbridge" } = {}) {
  const fetchMock = stubFetch();
  render(<ConnectedApp path="/start" mode="synthetic" />);
  fireEvent.change(await screen.findByLabelText("Issuer name", {}, { timeout: 5000 }), {
    target: { value: issuer },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  return fetchMock;
}

const disclosure = (name: RegExp) => screen.getByRole("button", { name });

function panelFor(trigger: HTMLElement) {
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error("Missing panel for " + trigger.textContent);
  return panel;
}

describe("a control the browser finds invalid", () => {
  it("says on each blank field, in the page's words, what it needs, and focuses the first", async () => {
    const fetchMock = await documents({ issuer: "" });
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    const name = screen.getByLabelText("Issuer name");
    const id = screen.getByLabelText("Issuer ID");
    await waitFor(() => {
      expect(name).toHaveFocus();
    });
    expect(screen.getAllByRole("alert").map((alert) => alert.textContent)).toEqual([
      "Enter the issuer's name.",
      "Enter an Issuer ID.",
    ]);
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAccessibleDescription("Enter the issuer's name.");
    expect(id).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: /^2 problems to fix: / })).toBeInTheDocument();
    // Nothing was sent: the step stays where it is.
    expect(screen.getByRole("heading", { name: "Documents" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual(["/connected/context"]);
    // The Issuer ID follows the name, so typing the name clears both.
    fireEvent.change(name, { target: { value: "Northbridge" } });
    expect(name).not.toHaveAttribute("aria-invalid");
    expect(id).not.toHaveAttribute("aria-invalid");
  });

  it("marks every invalid field and focuses the first, with microtasks between the events", async () => {
    await documents({ issuer: "" });
    // A browser runs microtasks between the invalid events of one check; jsdom does not, so the
    // events are dispatched one by one here, each in its own turn of the microtask queue.
    for (const label of ["Issuer name", "Issuer ID"]) {
      screen.getByLabelText(label).dispatchEvent(new Event("invalid", { cancelable: true }));
      await Promise.resolve();
    }
    await waitFor(() => {
      expect(screen.getByLabelText("Issuer name")).toHaveFocus();
    });
    expect(screen.getByLabelText("Issuer name")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Issuer ID")).toHaveAttribute("aria-invalid", "true");
  });

  it("says the Issuer ID's rule when the ID breaks it", async () => {
    await documents();
    fireEvent.change(screen.getByLabelText("Issuer ID"), { target: { value: "North Bridge" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Use letters a–z, digits and hyphens, starting with a letter or digit, up to 40 characters.",
    );
    expect(screen.getByLabelText("Issuer ID")).toHaveAttribute("aria-invalid", "true");
  });

  it("opens the closed section of an invalid control and marks it, so Review run never fails silently", async () => {
    const fetchMock = await documents();
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
    await screen.findByRole("heading", { name: "More context" });
    const turns = screen.getByLabelText("Turns per module");
    fireEvent.change(turns, { target: { value: "0" } });
    const trigger = disclosure(/^Model and modules\b/u);
    expect(panelFor(trigger)).toHaveAttribute("hidden", "until-found");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await waitFor(() => {
      expect(trigger).toHaveAttribute("aria-expanded", "true");
    });
    const message = await within(panelFor(trigger)).findByRole("alert");
    expect(message).toHaveTextContent("Enter a whole number from 1 to 64.");
    expect(turns).toHaveAttribute("aria-invalid", "true");
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
  });

  it("with invalid fields in two closed sections opens only the first's, marks both and focuses the first", async () => {
    const fetchMock = await documents();
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
    await screen.findByRole("heading", { name: "More context" });
    const cutoff = screen.getByLabelText("Research cutoff");
    const turns = screen.getByLabelText("Turns per module");
    fireEvent.change(cutoff, { target: { value: "2026-12-31" } });
    fireEvent.change(turns, { target: { value: "0" } });
    const dateSection = disclosure(/^Dates and periods\b/u);
    const modelSection = disclosure(/^Model and modules\b/u);
    expect(panelFor(dateSection)).toHaveAttribute("hidden", "until-found");
    expect(panelFor(modelSection)).toHaveAttribute("hidden", "until-found");
    // As Chromium does: one invalid event per failing control, in document order, with
    // microtasks run between them.
    for (const control of [cutoff, turns]) {
      control.dispatchEvent(new Event("invalid", { cancelable: true }));
      await Promise.resolve();
    }
    await waitFor(() => {
      expect(cutoff).toHaveFocus();
    });
    expect(dateSection).toHaveAttribute("aria-expanded", "true");
    expect(cutoff).toBeVisible();
    expect(panelFor(modelSection)).toHaveAttribute("hidden", "until-found");
    expect(cutoff).toHaveAccessibleDescription(
      /Research cutoff must be on or before the as-of date \(2026-10-31\)\./,
    );
    expect(turns).toHaveAttribute("aria-invalid", "true");
    expect(turns).toHaveAccessibleDescription("Enter a whole number from 1 to 64.");
    // A double click's second click, landing on the opened section's heading, leaves it open.
    fireEvent.click(dateSection, { detail: 2 });
    expect(dateSection).toHaveAttribute("aria-expanded", "true");
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
  });

  it.each([
    ["Facilities and deal terms", "Add facility", "Maturity"],
    ["Ratings", "Add rating", "As-of"],
  ])(
    "opens the closed section and the row of an invalid %s date the page has no words for",
    async (region, add, label) => {
      const fetchMock = await documents();
      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      await screen.findByRole("heading", { name: "Purpose" });
      fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
      await screen.findByRole("heading", { name: "More context" });
      const section = disclosure(/^Ratings, quotes and facilities\b/u);
      fireEvent.click(section);
      const rows = within(screen.getByRole("region", { name: region }));
      fireEvent.click(rows.getByRole("button", { name: add }));
      const date = rows.getByLabelText(label);
      const row = rows.getByRole("button", { name: /^(Facility|Rating) 1\b/u });
      expect(row).toHaveAttribute("aria-expanded", "true");
      fireEvent.click(section);
      expect(panelFor(section)).toHaveAttribute("hidden", "until-found");
      // The browser's own bubble stands for a control the page has no words for: the event is
      // not cancelled, and every closed disclosure that holds the control is opened for it.
      act(() => {
        expect(date.dispatchEvent(new Event("invalid", { cancelable: true }))).toBe(true);
      });
      expect(section).toHaveAttribute("aria-expanded", "true");
      expect(row).toHaveAttribute("aria-expanded", "true");
      expect(date).toBeVisible();
      expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
    },
  );

  it("cancels a double click's second press on a section heading, mousedown and click", async () => {
    await documents();
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
    await screen.findByRole("heading", { name: "More context" });
    const turns = screen.getByLabelText("Turns per module");
    fireEvent.change(turns, { target: { value: "0" } });
    // Pin the clock the handler reads, so a slow runner cannot move the 600 ms window.
    const start = Date.now();
    const now = vi.spyOn(Date, "now").mockReturnValue(start);
    try {
      turns.dispatchEvent(new Event("invalid", { cancelable: true }));
      await waitFor(() => {
        expect(turns).toHaveFocus();
      });
      const heading = disclosure(/^Model and modules\b/u);
      // fireEvent returns false when the event's default was prevented.
      expect(fireEvent.mouseDown(heading, { detail: 2 })).toBe(false);
      expect(fireEvent.click(heading, { detail: 2 })).toBe(false);
      expect(turns).toHaveFocus();
    } finally {
      now.mockRestore();
    }
  });

  it("lets a second press through once 600 ms have passed", async () => {
    await documents();
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
    await screen.findByRole("heading", { name: "More context" });
    const turns = screen.getByLabelText("Turns per module");
    fireEvent.change(turns, { target: { value: "0" } });
    // Pin the clock the handler reads, so a slow runner cannot move the 600 ms window.
    const start = Date.now();
    const now = vi.spyOn(Date, "now").mockReturnValue(start);
    try {
      turns.dispatchEvent(new Event("invalid", { cancelable: true }));
      await waitFor(() => {
        expect(turns).toHaveFocus();
      });
      const heading = disclosure(/^Model and modules\b/u);
      now.mockReturnValue(start + 600);
      expect(fireEvent.mouseDown(heading, { detail: 2 })).toBe(true);
    } finally {
      now.mockRestore();
    }
  });

  it("marks each field once when a double click checks the step twice in one task", async () => {
    await documents({ issuer: "" });
    for (const label of ["Issuer name", "Issuer ID", "Issuer name", "Issuer ID"]) {
      screen.getByLabelText(label).dispatchEvent(new Event("invalid", { cancelable: true }));
      await Promise.resolve();
    }
    expect(await screen.findByRole("button", { name: /^2 problems to fix: / })).toBeInTheDocument();
    expect(screen.getAllByRole("alert")).toHaveLength(2);
  });
});
