import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import {
  ANNUAL_SUMMARY,
  fillDocuments,
  setUpConnectedPage,
  standingApart,
  toContext,
  toPurpose,
} from "./connectedTesting";
import { TEMPLATE } from "./goldenFixtures";
import { chooseControl } from "./testControls";

setUpConnectedPage();

const TERMS = new File(["Preliminary loan terms"], "term-sheet.txt", { type: "text/plain" });

async function startRun(recordedStage?: string) {
  const navigate = vi.fn();
  const bodies = new Map<string, unknown>();
  const summary = {
    ...ANNUAL_SUMMARY,
    documents: [{ source: TERMS.name, kind: "summary_terms" }],
    modules: ["CP-0", "CP-4"],
  };
  const replies: Record<string, unknown> = {
    "/connected/context": {
      ...TEMPLATE,
      run: {
        ...TEMPLATE.run,
        ...(recordedStage !== undefined ? { deal_stage: recordedStage } : {}),
      },
    },
    "/api/submissions": { id: "sub-1" },
    "/api/submissions/sub-1/files?name=term-sheet.txt": { name: TERMS.name },
    "/api/submissions/sub-1/reading": summary,
    "/api/submissions/sub-1/summary": summary,
    "/api/submissions/sub-1/submit": { run: "20261031-120000-01" },
  };
  vi.stubGlobal(
    "fetch",
    standingApart((path, init) => {
      if (init?.method === "POST" && typeof init.body === "string") {
        const body: unknown = JSON.parse(init.body);
        bodies.set(path.split("/").at(-1) ?? "", body);
      }
      if (path.startsWith("/api/issuers/")) {
        return Promise.resolve(Response.json({ latest_run: "", runs: 0, latest_as_of: "" }));
      }
      return Promise.resolve(
        Object.hasOwn(replies, path)
          ? Response.json(replies[path])
          : Response.json({ error: `Unexpected request ${path}` }, { status: 404 }),
      );
    }),
  );
  render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
  await fillDocuments(TERMS);
  await toPurpose();
  chooseControl("Market view", "primary");
  await toContext();
  return { bodies, navigate };
}

function openStage() {
  fireEvent.click(screen.getByRole("button", { name: /^Ratings, quotes and facilities/u }));
  return screen.getByRole("combobox", { name: "Deal stage" });
}

function selectStage(stage: string) {
  const select = openStage();
  fireEvent.change(select, { target: { value: stage } });
  return select;
}

async function reviewRun() {
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  await screen.findByRole("heading", { name: "Review and start" });
}

async function submitRun() {
  fireEvent.click(screen.getByRole("checkbox", { name: /^Approve: I have read this summary/u }));
  fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
  fireEvent.click(await screen.findByRole("button", { name: "Start no-cost test" }));
}

describe("deal stage and legal documents in Run Start", () => {
  it.each([undefined, "", "marketed", "toString"])(
    "omits an unset, cleared or unrecognised stage (%s)",
    async (initial) => {
      const { bodies, navigate } = await startRun(initial);
      const stage = openStage();
      expect(stage).toHaveValue(initial === "marketed" ? "marketed" : "");
      const unstated = within(stage).getByRole("option", { name: "Not stated" });
      expect(unstated).toHaveAttribute("value", "");
      if (initial === "marketed") fireEvent.change(stage, { target: { value: "" } });
      fireEvent.click(screen.getByRole("button", { name: "Add facility" }));
      fireEvent.change(screen.getByLabelText("Facility ID"), { target: { value: "TL-B" } });
      await reviewRun();
      await submitRun();
      await waitFor(() => {
        expect(navigate).toHaveBeenCalledWith("/run/20261031-120000-01");
      });
      expect(bodies.get("summary")).toMatchObject({
        context: { deal_terms: [{ facility_id: "TL-B" }] },
      });
      expect(bodies.get("summary")).not.toHaveProperty("context.run.deal_stage");
      expect(bodies.get("submit")).not.toHaveProperty("answers.context.run.deal_stage");
    },
  );

  it("submits marketed summary terms without an agreement or facilities", async () => {
    const { bodies, navigate } = await startRun();
    const stage = selectStage("marketed");
    expect(stage).toHaveClass("min-h-8", "min-w-8");
    expect(stage).toHaveAttribute("aria-describedby");
    expect(stage).toHaveAccessibleDescription(/Facility rows are optional.*Legal & covenants/u);
    expect(
      within(stage)
        .getAllByRole("option")
        .map((option) => option.getAttribute("value")),
    ).toEqual(["", "pre_launch", "marketed", "priced", "executed", "secondary"]);

    fireEvent.click(screen.getByRole("button", { name: /^Legal documents/u }));
    const legal = screen.getByRole("combobox", { name: "Legal documents" });
    fireEvent.change(legal, { target: { value: "summary_terms" } });
    expect(legal).toHaveAccessibleDescription(/Legal & covenants.*Provisional Terms/u);
    expect(screen.queryByLabelText("The agreement")).toBeNull();

    await reviewRun();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const review = within(screen.getByRole("region", { name: "What will run" }));
    expect(review.getByText("Marketed", { exact: true })).toBeVisible();
    expect(review.getByText("Summary terms / term sheet (Provisional Terms)")).toBeVisible();
    await submitRun();
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/20261031-120000-01");
    });
    expect(bodies.get("summary")).toMatchObject({
      context: {
        run: { run_type: "primary", deal_stage: "marketed" },
        attachments: { legal_documents: "summary_terms" },
        deal_terms: [],
      },
    });
    expect(bodies.get("submit")).toEqual({ answers: bodies.get("summary"), digest: "approved" });
  });

  it("allows a pre-launch run without facility rows", async () => {
    const { bodies } = await startRun();
    selectStage("pre_launch");
    await reviewRun();
    expect(bodies.get("summary")).toMatchObject({
      context: { run: { deal_stage: "pre_launch" }, deal_terms: [] },
    });
  });

  it("keeps ratings in the collapsed summary when facilities are optional", async () => {
    await startRun();
    selectStage("pre_launch");
    const ratings = within(screen.getByRole("region", { name: "Ratings" }));
    fireEvent.click(ratings.getByRole("button", { name: "Add rating" }));
    fireEvent.change(ratings.getByLabelText(/^Agency/u), { target: { value: "Moody's" } });
    const deal = screen.getByRole("button", { name: /^Ratings, quotes and facilities/u });
    fireEvent.click(deal);
    expect(deal).toHaveAttribute("aria-expanded", "false");
    expect(deal).toHaveTextContent("Pre-launch · 1 rating · no quotes · no facilities (optional)");
  });

  it("requires fresh approval after a reviewed deal stage changes", async () => {
    await startRun("marketed");
    await reviewRun();
    const approval = { name: /^Approve: I have read this summary/u };
    fireEvent.click(screen.getByRole("checkbox", approval));
    expect(screen.getByRole("checkbox", approval)).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit context" }));
    selectStage("pre_launch");
    expect(
      screen.getByText(
        "You changed the deal stage, so the approval and your decisions were cleared. Decide again.",
      ),
    ).toBeVisible();
    await reviewRun();
    expect(screen.getByRole("checkbox", approval)).not.toBeChecked();
  });

  it.each([undefined, "priced", "executed", "secondary"])(
    "requires a primary facility unless an early stage is stated (%s)",
    async (stage) => {
      const { bodies } = await startRun();
      if (stage !== undefined) selectStage(stage);
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Add at least one facility in Facilities and deal terms.",
      );
      expect(bodies.has("summary")).toBe(false);
      fireEvent.change(screen.getByRole("combobox", { name: "Deal stage" }), {
        target: { value: "marketed" },
      });
      await reviewRun();
    },
  );
});
