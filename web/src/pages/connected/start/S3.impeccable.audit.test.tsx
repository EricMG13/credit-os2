/**
 * S3.4 answer key (SPEC-targets.md): E-ST-11 card note, E-ST-13, E-ST-04 page, E-ST-05, E-ST-02.
 * Each test reads the rendered surface where the Impeccable review saw the fault (M1-M3, L4, L5).
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { setUpConnectedPage, standingApart } from "./connectedTesting";
import {
  FROM_REFUSAL,
  PREFLIGHT_GUIDANCE,
  STEP_GUIDANCE,
  type IntakeView,
  type Review,
} from "./intake";
import { IntakePanels } from "./IntakePanels";
import { PurposeFields } from "./PurposeStep";
import { ReviewConfirmation } from "./ReviewStep";

setUpConnectedPage();
afterEach(cleanup);

const caps = { credit_snapshot: "30", custom: "50" };
const context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
  submission_caps_usd: caps,
};

function serve(extra: Record<string, () => Response> = {}) {
  const entries: Record<string, () => Response> = {
    "/connected/context": () => Response.json(context),
    "/api/submissions": () => Response.json({ id: "sub-1" }),
    ...extra,
  };
  const issuerLookup = () => Response.json({ latest_run: "", runs: 0, latest_as_of: "" });
  const handler = vi.fn((path: string) => {
    const answer = path.startsWith("/api/issuers/") ? issuerLookup : entries[path];
    if (!answer) throw new Error(`Unexpected request ${path}`);
    return Promise.resolve(answer());
  });
  vi.stubGlobal("fetch", standingApart(handler));
}

const lookupLatest = () =>
  fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));

const purposeView = (pathway: string, synthetic = true) =>
  ({
    caps: { custom: "50", credit_snapshot: "30" },
    run: { pathway, run_type: "research", case_kind: "synthetic" },
    earnings: false,
    level: "advanced",
    effort: "balanced",
    modules: ["CP-0"],
    busy: undefined,
    synthetic,
    changePathway: () => undefined,
    changePurpose: () => undefined,
    changeRun: () => undefined,
    changeLevel: () => undefined,
    chooseModules: () => undefined,
  }) as unknown as IntakeView;

describe("M1 (E-ST-11): the Custom walkthroughs as a grid in a Well", () => {
  it("draws Walkthrough | Issuer · as-of | Files, files as mono tags and executed as a badge", () => {
    render(<PurposeFields view={purposeView("custom")} />);
    const grid = screen.getByRole("table", { name: "Custom selection walkthroughs" });
    const heads = within(grid)
      .getAllByRole("columnheader")
      .map((head) => head.textContent);
    expect(heads).toEqual(["Walkthrough", "Issuer · as-of", "Files"]);
    const rows = within(grid).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(4);
    const structural = within(rows[0] as HTMLElement);
    expect(structural.getByText("Structural priority")).toBeVisible();
    expect(structural.getByText(/Northbridge Synthetic Group/)).toHaveTextContent("2025-03-31");
    const tags = within(grid).getAllByText("northbridge-filing.txt");
    expect(tags).toHaveLength(4);
    for (const tag of tags) expect(tag.tagName).toBe("CODE");
    expect(structural.getByText("executed").tagName).not.toBe("LI");
    expect(within(grid).getAllByText("executed")).toHaveLength(2);
    expect(grid.closest("div")?.className).toContain("bg-surface-subtle");
  });

  it("is drawn only when Custom selection is the chosen pathway", () => {
    render(<PurposeFields view={purposeView("credit_snapshot")} />);
    expect(screen.queryByRole("table", { name: "Custom selection walkthroughs" })).toBeNull();
    expect(screen.queryByText(/Structural priority/)).toBeNull();
    expect(screen.queryByLabelText("Custom selection walkthroughs")).toBeNull();
  });

  it("names each walkthrough once: the general note no longer lists them", () => {
    render(<PurposeFields view={purposeView("custom")} />);
    expect(screen.getAllByText(/Structural priority/)).toHaveLength(1);
    expect(document.body.textContent).toContain(
      "The Custom selection walkthroughs cover four documented first runs, each with its own issuer, as-of date and files.",
    );
  });
});

describe("M2 (E-ST-13): the ?from= refusal at the top of Documents", () => {
  // The one shared constant: a drift between StartRun and the step breaks the first test below.
  const sentence = FROM_REFUSAL;

  it("says the sentence the answer key names, whatever the constant", () => {
    expect(FROM_REFUSAL).toBe("No earlier run was found with that ID. The form is empty.");
  });

  it("sits above the document drop zone, outside Issuer and case date", async () => {
    const refused = () => Response.json({ error: "unknown run" }, { status: 404 });
    serve({ "/api/runs/nope/inputs": refused });
    render(<ConnectedApp path="/start" search="?from=nope" mode="synthetic" />);
    const note = await screen.findByText(sentence, {}, { timeout: 5000 });
    const heading = screen.getByRole("heading", { name: "Issuer and case date" });
    const dropZone = screen.getByLabelText("Documents");
    expect(note.compareDocumentPosition(dropZone) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(note.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText(/unknown run/)).toBeNull();
  });

  it("keeps the in-section note for a latest-run lookup", async () => {
    serve();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer ID", {}, { timeout: 5000 }), {
      target: { value: "northbridge" },
    });
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
    lookupLatest();
    const note = await screen.findByText("No earlier run was found for this issuer.");
    const heading = screen.getByRole("heading", { name: "Issuer and case date" });
    expect(heading.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("M3 (E-ST-04): the nameless local slot", () => {
  const LOCAL =
    'No analyst name is set for this device. Restart the service with --local-user "First Last" to prepare runs.';

  it("keeps Your name and Required above the slot and the flag on one line in code", async () => {
    serve({
      "/connected/context": () =>
        Response.json({ ...context, run_access: { can_prepare: true, analyst_name: null } }),
      "/auth/me": () =>
        Response.json({
          account: { id: 1, display_name: "T", profile_type: "analyst", local: true },
        }),
    });
    render(<ConnectedApp path="/start" mode="live" signIn />);
    const flag = await screen.findByText('--local-user "First Last"', {}, { timeout: 5000 });
    expect(flag.tagName).toBe("CODE");
    expect(flag.className).toContain("whitespace-nowrap");
    const slot = flag.closest("[data-field='submitted_by']");
    expect(slot).not.toBeNull();
    expect(slot?.textContent).toBe(LOCAL);
    const label = screen.getByText("Your name");
    expect(
      label.compareDocumentPosition(slot as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(label.parentElement).toHaveTextContent("Required");
  }, 30000);
});

describe("L4 (E-ST-05): the review-only span", () => {
  const review = {
    id: "sub-1",
    cap: "30",
    attachmentNames: {},
    answers: {
      context: {
        run: { as_of: "2025-03-31", pathway: "credit_snapshot", case_kind: "private" },
        identity: { issuer_name: "Northbridge", issuer_id: "northbridge" },
      },
      modules: [],
      submitted_by: "Ana L",
    },
    summary: { items: [], documents: [], ignored: [], modules: ["CP-0"], omitted: [], changes: "" },
  } as unknown as Review;

  it("gives the action only once the unverified-pair sentence is shown", () => {
    render(
      <ReviewConfirmation
        modelVerified={false}
        reviewOnly
        idNote=""
        review={review}
        accepted={new Set()}
        approved
        checksComplete
        error=""
        submitUncertain={false}
        capText="USD 30.00"
        capAvailable
        synthetic={false}
        ready="ready"
        onAccept={vi.fn()}
        onApprove={vi.fn()}
        onEdit={vi.fn()}
        onModules={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );
    const cost = document.getElementById("run-submit-cost")?.textContent ?? "";
    expect(cost).toContain(
      "Submit is unavailable: this model and effort are not verified for this service.",
    );
    expect(cost).toContain(
      "Ask the person running Credit OS to start the service with --copilot-preflight.",
    );
    expect(cost).not.toContain("You can prepare and review this run");
    expect(cost).not.toContain("Paid Submit needs a verified model and effort.");
    expect(cost).not.toContain("Refreshing or leaving");
  });

  it("removes Copilot jargon from PREFLIGHT_GUIDANCE and IntakePanels readiness row", () => {
    expect(PREFLIGHT_GUIDANCE).toContain("Paid Submit needs a verified model and effort.");
    expect(PREFLIGHT_GUIDANCE).not.toMatch(/verified Copilot/i);
    expect(STEP_GUIDANCE.purpose).toMatch(/USD cap|maximum spend/i);
    const view = {
      ...purposeView("credit_snapshot", false),
      step: "documents",
      canRead: false,
      documentRows: [],
      inspected: new Map(),
      ignored: new Map(),
      shownDocs: [],
      repeatedContent: new Map(),
      publicFilings: { open: false, openPanel: vi.fn(), busy: false },
      comparison: { name: "", holds: "", files: [], fileProblem: "" },
      standing: { problem: "", working: {}, notes: {} },
      identity: { issuer_name: "", issuer_id: "" },
      issuerId: "",
      submittedBy: "",
      requested: ["CP-0"],
      read: false,
      inspections: 0,
      attachments: {},
      fileChoices: {},
      legal: "none",
      analystNote: "",
      newest: "",
      forms: {},
      rawModuleOptions: undefined,
      carriedAssumptionPins: [],
      valuation: {},
      moduleOptions: {},
      assumptions: {},
      copilotModels: { gpt: ["balanced"] },
      model: "gpt",
      effort: "balanced",
      turns: "32",
    } as unknown as IntakeView;
    render(
      <IntakePanels
        step="documents"
        error=""
        otherProblems={[]}
        accepted={new Set()}
        approved={false}
        checksComplete
        submitUncertain={false}
        capText="USD 30.00"
        cap={30}
        synthetic={false}
        view={view}
        folderInput={{ current: null }}
        title="Documents"
        previous={null}
        next="Continue to purpose"
        readiness={[]}
        focusHeading={false}
        onAccept={vi.fn()}
        onApprove={vi.fn()}
        onEdit={vi.fn()}
        onModules={vi.fn()}
        onSubmit={vi.fn()}
        onAdvance={vi.fn()}
        onPrevious={vi.fn()}
      />,
    );
    const rail = screen.getByRole("complementary", { name: "Readiness" });
    expect(within(rail).getByText("Verified model and effort")).toBeVisible();
    expect(rail.textContent).not.toMatch(/Copilot/i);
    expect(within(rail).getByText(/set at Step 2/i)).toBeVisible();
  });
});

describe("L5 (E-ST-02): the Issuer ID helper", () => {
  const helper = "Letters a–z, digits and hyphens, up to 40 characters.";

  it("is hidden while the field error is shown and back once it clears", async () => {
    serve();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    const id = await screen.findByLabelText("Issuer ID", {}, { timeout: 5000 });
    expect(screen.getByText(helper)).toBeVisible();
    fireEvent.change(id, { target: { value: "Bad_ID!" } });
    lookupLatest();
    const invalid = "Enter an issuer ID using letters a–z, digits or hyphens.";
    expect(await screen.findByText(invalid)).toBeVisible();
    expect(screen.queryByText(helper)).toBeNull();
    expect(id).toHaveAccessibleDescription(invalid);
    fireEvent.change(id, { target: { value: "northbridge" } });
    await waitFor(() => {
      expect(screen.getByText(helper)).toBeVisible();
    });
  });
});
