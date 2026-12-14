import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";
import { SelectField, carriedModules, stepOfField } from "./StartRun";
import { moduleName, pathwayModules } from "./api";
import { chooseControl } from "./start/testControls";
import {
  context,
  file,
  plan,
  testingFetch,
  fillInputs,
  typeDate,
  typeName,
  review,
  advanceToPurpose,
  advanceToContext,
  approve,
  FIX,
  cascade,
} from "./ConnectedApp.support";

function openModelAndModules() {
  const closed = screen.queryByRole("button", { name: /^Model and modules\b/u, expanded: false });
  if (closed) fireEvent.click(closed);
}

describe("connected run start: what an acceptance carries to", () => {
  const limitBox = () =>
    screen.findByRole("checkbox", { name: "I accept this limit and its 2 consequences" });
  const approvalBox = () =>
    screen.getByRole("checkbox", { name: /Approve: I have read this summary/ });

  async function acceptThenEdit(edit: string) {
    await review();
    fireEvent.click(await limitBox());
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: edit }));
  }

  it("describes each group's checkbox by its first cause", async () => {
    const gap = {
      id: "run:portfolio-missing",
      scope: "run",
      outcome: "gap",
      reason: "No portfolio workbook.",
      fix: "Attach the portfolio workbook.",
    };
    testingFetch({ ...plan, items: [...cascade, gap] });
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    expect(await limitBox()).toHaveAccessibleDescription("Legal documents declared none.");
    expect(
      screen.getByRole("checkbox", { name: "I accept this limit" }),
    ).toHaveAccessibleDescription("No portfolio workbook.");
  });

  it("drops an acceptance when a different issuer name is typed", async () => {
    testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="live" />);
    await acceptThenEdit("Edit issuer and documents");
    fireEvent.change(screen.getByLabelText("Issuer name"), {
      target: { value: "Other Issuer plc" },
    });
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).not.toBeChecked();
    expect(approvalBox()).toBeDisabled();
  });

  it("drops an acceptance when a different issuer ID is typed", async () => {
    testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="live" />);
    await acceptThenEdit("Edit issuer and documents");
    fireEvent.change(screen.getByLabelText("Issuer ID"), { target: { value: "another-issuer" } });
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).not.toBeChecked();
    expect(approvalBox()).toBeDisabled();
  });

  it("keeps an acceptance across a stepper hop between form steps", async () => {
    testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="live" />);
    await acceptThenEdit("Edit context");
    fireEvent.click(screen.getByRole("button", { name: "Go back to Purpose" }));
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).toBeChecked();
    expect(approvalBox()).not.toBeChecked();
  });

  it("drops an acceptance when another pathway is chosen", async () => {
    const base = testingFetch({ ...plan, items: cascade });
    let summaries = 0;
    vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
      if (!path.endsWith("/summary")) return base(path, init);
      summaries += 1;
      return summaries === 1
        ? base(path, init)
        : Promise.resolve(Response.json({ ...plan, cap: "50", items: cascade }));
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await acceptThenEdit("Edit purpose and modules");
    fireEvent.click(screen.getByRole("radio", { name: "Deep credit assessment" }));
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit, spend up to USD 50.00" });
    expect(await limitBox()).not.toBeChecked();
    expect(approvalBox()).toBeDisabled();
  });

  it("uses a carried acceptance once: a refused submit leaves nothing for the next review", async () => {
    testingFetch({ ...plan, items: cascade }, () =>
      Response.json({ error: "stale" }, { status: 400 }),
    );
    render(<ConnectedApp path="/start" mode="live" />);
    await acceptThenEdit("Edit context");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).toBeChecked();
    approve();
    fireEvent.click(screen.getByRole("button", { name: "Submit, spend up to USD 30.00" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run, up to USD 30.00" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Review the run again before submitting.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).not.toBeChecked();
    expect(approvalBox()).toBeDisabled();
  });

  it("counts a group with only some members accepted as undecided", async () => {
    const gap = {
      id: "run:portfolio-missing",
      scope: "run",
      outcome: "gap",
      reason: "No portfolio workbook.",
      fix: "Attach the portfolio workbook.",
    };
    const first = [...cascade, gap];
    const revised = first.map((item, i) =>
      i === 2 ? { ...item, reason: "Expected to be limited through CP-2A (revised)." } : item,
    );
    const base = testingFetch({ ...plan, items: first });
    let summaries = 0;
    vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
      if (!path.endsWith("/summary")) return base(path, init);
      summaries += 1;
      return summaries === 1
        ? base(path, init)
        : Promise.resolve(Response.json({ ...plan, items: revised }));
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await review();
    fireEvent.click(await limitBox());
    fireEvent.click(screen.getByRole("checkbox", { name: "I accept this limit" }));
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit context" }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "I accept this limit" })).toBeChecked();
    expect(screen.getByText("1 decision left before you can approve.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Limits to decide" })).toHaveTextContent(
      "1 of 2 decided",
    );
    expect(approvalBox()).toBeDisabled();
  });

  it("carries nothing after Use inputs from latest run", async () => {
    testingFetch({ ...plan, items: cascade }, undefined, {
      "/api/issuers/acme": { latest_run: "earlier", runs: 1, latest_as_of: "2026-09-30" },
      "/api/runs/earlier/inputs": {
        issuer_id: "acme",
        issuer_name: "Acme",
        level: "basic",
        max_turns: 32,
        modules: [],
        context: null,
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" mode="live" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), { target: { value: "Acme" } });
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await limitBox());
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByRole("button", { name: "This is a different issuer" });
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await limitBox()).not.toBeChecked();
    expect(approvalBox()).toBeDisabled();
  });
});

describe("connected run start: leave out modules that would refuse", () => {
  const refusing = [
    {
      id: "CP-4:declared-none",
      scope: "CP-4",
      outcome: "will_refuse",
      reason: "Legal documents declared none.",
      fix: FIX,
      inherited_from: [],
    },
    {
      id: "CP-4C:from:CP-4",
      scope: "CP-4C",
      outcome: "will_refuse",
      reason: "Expected to refuse because it reads CP-4.",
      fix: "",
      inherited_from: ["CP-4"],
    },
    {
      id: "CP-2A:from:CP-4",
      scope: "CP-2A",
      outcome: "limited",
      reason: "Expected to be limited because it reads CP-4.",
      fix: "",
      inherited_from: ["CP-4"],
    },
  ];

  function summaryBodies(fetchMock: ReturnType<typeof testingFetch>) {
    return fetchMock.mock.calls
      .filter(([path]) => path.endsWith("/summary"))
      .map(([, init]) => {
        const body = init?.body;
        return JSON.parse(typeof body === "string" ? body : "null") as { modules: string[] };
      });
  }

  it("leaves the modules out, makes a new summary, and puts them back", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "20", items: refusing });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Distressed & Restructuring/ }));
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: "How to lift it" }));
    const leave = await screen.findByRole("button", {
      name: "Leave out Legal & covenants and Recovery & fulcrum",
    });
    expect(screen.getAllByRole("button", { name: /^Leave out / })).toHaveLength(1);
    expect(screen.queryByText(/^Left out:/)).toBeNull();
    const everyModule = pathwayModules("distressed_restructuring");
    fireEvent.click(leave);
    expect(
      screen.queryByRole("checkbox", { name: /Approve: I have read this summary/ }),
    ).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await screen.findByText("Left out: Legal & covenants, Recovery & fulcrum");
    expect(summaryBodies(fetchMock)[1]?.modules).toEqual(
      everyModule.filter((code) => code !== "CP-4" && code !== "CP-4C"),
    );
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Put back" }));
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await vi.waitFor(() => {
      expect(summaryBodies(fetchMock)).toHaveLength(3);
    });
    expect(summaryBodies(fetchMock)[2]?.modules).toEqual([]);
  });
});

describe("connected run start: the Basic run sends what it sent before", () => {
  const entered = "Compare the covenant package with the last amendment.";
  const sentBody = (fetchMock: ReturnType<typeof testingFetch>) => {
    const body = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
    return JSON.parse(typeof body === "string" ? body : "null") as unknown;
  };

  it("N8 sends no modules, the Basic settings and the entered context", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Anything the analysis should know"), {
      target: { value: entered },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(sentBody(fetchMock)).toEqual({
      context: {
        run: {
          as_of: "2026-10-31",
          cutoff: "2026-10-31",
          pathway: "credit_snapshot",
          case_kind: "synthetic",
        },
        identity: { issuer_name: "Synthetic Générale", issuer_id: "synthetic-generale" },
        research_questions: [{ text: entered, focus_module: "" }],
      },
      modules: [],
      level: "basic",
      max_turns: 32,
      model: "gpt",
      effort: "balanced",
      submitted_by: "Ana L",
    });
  });

  it("N8b asks for no reporting currency and sends none: the library reads CP-1's", async () => {
    // docs/rulings/2026-11-16-reporting-currency-from-sources.md: the template's USD is not shown.
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    expect(screen.queryByLabelText("Reporting currency")).toBeNull();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(screen.queryByText("Reporting currency")).toBeNull();
    const body = sentBody(fetchMock) as { context: { run: Record<string, unknown> } };
    expect(Object.keys(body.context.run)).not.toContain("reporting_currency");
  });

  it("N9 sends the pathway's modules without the left-out ones, the rest as in N8", async () => {
    const fetchMock = testingFetch({
      ...plan,
      cap: "20",
      items: [
        {
          id: "CP-4:declared-none",
          scope: "CP-4",
          outcome: "will_refuse",
          reason: "No agreement is chosen among the documents.",
          fix: FIX,
          inherited_from: [],
        },
        {
          id: "CP-4C:from:CP-4",
          scope: "CP-4C",
          outcome: "will_refuse",
          reason: "Expected to refuse because it reads CP-4.",
          fix: "",
          inherited_from: ["CP-4"],
        },
      ] as never,
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Distressed & Restructuring/ }));
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: "How to lift it" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Leave out Legal & covenants and Recovery & fulcrum",
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await screen.findByText("Left out: Legal & covenants, Recovery & fulcrum");
    const bodies = fetchMock.mock.calls
      .filter(([path]) => path.endsWith("/summary"))
      .map(
        ([, init]) => JSON.parse(typeof init?.body === "string" ? init.body : "null") as unknown,
      );
    expect(bodies[1]).toEqual({
      context: {
        run: {
          as_of: "2026-10-31",
          cutoff: "2026-10-31",
          pathway: "distressed_restructuring",
          run_type: "research",
          case_kind: "synthetic",
        },
        identity: { issuer_name: "Synthetic Générale", issuer_id: "synthetic-generale" },
      },
      modules: [
        "CP-0",
        "CP-1",
        "CP-1A",
        "CP-1C",
        "CP-DR",
        "CP-NEWS",
        "CP-2",
        "CP-2A",
        "CP-2E",
        "CP-2G",
        "CP-2H",
        "CP-5",
      ],
      level: "basic",
      max_turns: 32,
      model: "gpt",
      effort: "balanced",
      submitted_by: "Ana L",
    });
  });
});

describe("connected run start: readiness after going back, and repeated announcements", () => {
  const rowOf = (name: string) =>
    within(screen.getByRole("complementary", { name: "Readiness" }))
      .getByText(name)
      .closest("li");
  const earlier = {
    issuer_id: "northbridge",
    issuer_name: "Northbridge",
    level: "basic",
    max_turns: 32,
    modules: [],
    context: { ...context, run: { ...context.run, as_of: "" } },
    files: [{ name: file.name, size: file.size }],
  };

  async function chosenPurpose() {
    testingFetch({ ...plan, cap: "50" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
    fireEvent.click(screen.getByRole("radio", { name: "Deep credit assessment" }));
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
    advanceToContext();
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
  }

  it("keeps Purpose chosen met after Previous", async () => {
    await chosenPurpose();
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Purpose" });
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Documents" });
    expect(screen.getByText(/^2 of 4 ready/)).toBeInTheDocument();
  });

  it("keeps Purpose chosen met after the stepper and after Edit on the review", async () => {
    await chosenPurpose();
    fireEvent.click(screen.getByRole("button", { name: "Go back to Documents" }));
    await screen.findByRole("heading", { name: "Documents" });
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
    expect(screen.getByText(/^2 of 4 ready/)).toBeInTheDocument();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(screen.getByText(/of 4 ready · Paid-run cap USD 50\.00$/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    await screen.findByRole("heading", { name: "Documents" });
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
  });

  it("returns Purpose chosen to not met on a carry-over and on a reset", async () => {
    testingFetch(plan, undefined, {
      "/api/issuers/northbridge": {
        latest_run: "latest-case",
        runs: 1,
        latest_as_of: "2025-03-31",
      },
      "/api/runs/latest-case/inputs": earlier,
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Go back to Documents" }));
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByRole("button", { name: "This is a different issuer" });
    expect(rowOf("Purpose chosen")).toHaveTextContent("Not met");
    typeDate();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Go back to Documents" }));
    expect(rowOf("Purpose chosen")).not.toHaveTextContent("Not met");
    fireEvent.click(screen.getByRole("button", { name: "This is a different issuer" }));
    expect(rowOf("Purpose chosen")).toHaveTextContent("Not met");
  });

  it("announces a second inspection with the same result again", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    const status = (await screen.findByText("1 document inspected, 0 ignored.")).closest(
      "[role=status]",
    );
    const records: MutationRecord[] = [];
    const observer = new MutationObserver((seen) => records.push(...seen));
    observer.observe(status as Element, { childList: true, characterData: true, subtree: true });
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    await screen.findByRole("button", { name: "Reading documents…" });
    await screen.findByRole("button", { name: "Inspect documents" });
    records.push(...observer.takeRecords());
    observer.disconnect();
    expect(records.length).toBeGreaterThan(0);
  });

  it("draws no inspection line once no document is left", async () => {
    const fetchMock = testingFetch(plan, undefined, {
      "/api/submissions/sub-1/reading": () =>
        Promise.resolve(
          Response.json({
            documents: fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")
              ? []
              : plan.documents,
            ignored: [],
            error: "",
          }),
        ),
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    await screen.findByText("1 document inspected, 0 ignored.");
    fireEvent.click(screen.getByRole("button", { name: `Remove ${file.name}` }));
    await screen.findByText("No documents yet.");
    expect(screen.queryByText(/documents? inspected/)).toBeNull();
  });

  it("says None needed, not 0 of 0, when the review has no limit groups", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    const row = rowOf("Decisions made");
    expect(row).toHaveTextContent("None needed");
    expect(row).not.toHaveTextContent("0 of 0");
    expect(row).not.toHaveTextContent("Not met");
  });

  it("says the cap is unavailable on the one line when the service sends none", async () => {
    testingFetch(plan, undefined, {
      "/connected/context": { ...context, submission_caps_usd: {} },
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    expect(screen.getByText("1 of 5 ready · Cap unavailable")).toBeInTheDocument();
  });

  it("leaves focus alone when the pressed button became a different control", async () => {
    // jsdom does not drop focus when a fieldset is disabled; the service call does it here.
    testingFetch(plan, undefined, {
      "/api/issuers/northbridge": {
        latest_run: "latest-case",
        runs: 1,
        latest_as_of: "2025-03-31",
      },
      "/api/runs/latest-case/inputs": () => {
        if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        return Promise.resolve(Response.json(earlier));
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    const pressed = screen.getByRole("button", { name: "Use inputs from latest run" });
    pressed.focus();
    fireEvent.click(pressed);
    await screen.findByText(/Using an earlier run as a starting point/);
    await waitFor(() => expect(pressed).toBeEnabled());
    expect(pressed).toHaveTextContent("This is a different issuer");
    expect(document.activeElement).not.toBe(pressed);
  });
});

describe("select field with both help and a problem", () => {
  it("draws both and keeps both in the description", () => {
    render(
      <SelectField
        title="Legal documents"
        value=""
        choices={{ "": "None", agreement: "Agreement" }}
        onChange={vi.fn()}
        help="Pick the kind of legal document."
        problemField="agreement"
        problem={{ name: "Error", message: "Choose the agreement.", field: "agreement" }}
      />,
    );
    const select = screen.getByRole("combobox", { name: "Legal documents" });
    expect(screen.getByText("Pick the kind of legal document.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Choose the agreement.");
    expect(select).toHaveAttribute("aria-invalid", "true");
    expect(select).toHaveAccessibleDescription(
      "Pick the kind of legal document. Choose the agreement.",
    );
  });
});

describe("connected run start: one mechanism for a refusal that names a control", () => {
  const P1 = "assumptions.cp4c.ev_multiple: must be 99.99 or less.";
  const P1_LINE = "Scenario assumptions · Recovery & fulcrum · EV multiple: must be 99.99 or less.";
  const P3 = "deal_terms[0].size_m: is required.; assumptions.cp2e.rate_shocks_bps: is required.";
  const FACILITY_LINE = "Facilities and deal terms · Facility 1 · Size (m): is required.";
  const RATES_LINE = "Scenario assumptions · Rates, FX & hedging · Rate shocks (bps): is required.";

  /** The summary answers with each reply in turn, the last one repeating. */
  function answering(...replies: object[]) {
    let at = 0;
    return testingFetch(plan, undefined, {
      "/api/submissions/sub-1/summary": () =>
        Promise.resolve(Response.json(replies[Math.min(at++, replies.length - 1)])),
    });
  }
  const stepHeading = (step: "documents" | "purpose" | "context") =>
    ({ documents: "Documents", purpose: "Purpose", context: "More context" })[step];
  const refused = (error: string) => ({ ...plan, error, digest: "" });

  async function advancedReview(replies: object[]) {
    answering(...replies);
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: "Deep credit assessment" }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  }
  const noticeOf = (text: string) =>
    screen.getAllByRole("alert").find((alert) => alert.textContent.includes(text));

  it("N4 shows a refused assumption on its section, opened and focused, not in the notice", async () => {
    await advancedReview([refused(P1)]);
    const footer = await screen.findByRole("button", { name: `1 problem to fix: ${P1_LINE}` });
    expect(footer).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: stepHeading(stepOfField("assumptions")) }),
    ).toBeInTheDocument();
    const section = screen.getByRole("button", { name: /^Scenario assumptions\b/u });
    await waitFor(() => expect(section).toHaveAttribute("aria-expanded", "true"));
    const panel = document.getElementById(section.getAttribute("aria-controls") ?? "");
    const control = document.querySelector<HTMLElement>('[data-field="assumptions"]');
    expect(control).not.toBeNull();
    expect(panel).toContainElement(control);
    await waitFor(() => expect(control).toHaveFocus());
    expect(control).toHaveAttribute("aria-invalid", "true");
    expect(control).toHaveAccessibleDescription(P1_LINE);
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.getByRole("alert")).toBe(document.getElementById("error-assumptions"));
  });

  it("N5 sends the facility problem to the Facilities control and keeps the other in the notice", async () => {
    await advancedReview([refused(P3)]);
    await screen.findByRole("button", { name: `1 problem to fix: ${FACILITY_LINE}` });
    expect(
      screen.getByRole("heading", { name: stepHeading(stepOfField("deal_terms")) }),
    ).toBeInTheDocument();
    const control = document.querySelector<HTMLElement>('[data-field="deal_terms"]');
    await waitFor(() => expect(control).toHaveFocus());
    expect(control).toHaveAccessibleDescription(FACILITY_LINE);
    const notice = noticeOf(RATES_LINE);
    expect(notice).toBeDefined();
    expect(notice).toHaveTextContent(RATES_LINE);
    expect(notice).not.toHaveTextContent("Facility 1");
    expect(within(notice as HTMLElement).queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getAllByRole("alert")).toHaveLength(2);
  });

  it("N6 keeps a refusal that names no control in the notice only", async () => {
    await advancedReview([refused("foo.bar: must be x.")]);
    expect(await screen.findByRole("alert")).toHaveTextContent("foo.bar: must be x.");
    expect(document.querySelector('[aria-invalid="true"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /problem to fix/ })).toBeNull();
  });

  it("N7 clears the field message and the footer once the value is corrected and reviewed again", async () => {
    await advancedReview([refused(P1), { ...plan, cap: "50" }]);
    await screen.findByRole("button", { name: `1 problem to fix: ${P1_LINE}` });
    const control = document.querySelector<HTMLElement>('[data-field="assumptions"]');
    await waitFor(() => expect(control).toHaveFocus());
    fireEvent.click(control as HTMLElement);
    expect(control).not.toHaveAttribute("aria-invalid");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(document.getElementById("error-assumptions")).toBeNull();
    expect(screen.queryByRole("button", { name: /problem to fix/ })).toBeNull();
  });
});

describe("connected run start: a refusal goes to a control only when it is drawn", () => {
  const OPTIONS = "module_options.cp3_mode: is required.";
  async function reviewOn(pathway: string, error: string, level = "advanced") {
    testingFetch({ ...plan, cap: "50", error, digest: "" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: pathway }));
    chooseControl("Run form level", level);
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  }

  it("keeps a Module options refusal in the notice on a pathway with neither CP-3 nor CP-6", async () => {
    await reviewOn("Lite credit assessment", OPTIONS);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Module options");
    expect(document.querySelector('[aria-invalid="true"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /problem to fix/ })).toBeNull();
  });

  it("routes the same refusal to its control, open, on Deep credit assessment", async () => {
    await reviewOn("Deep credit assessment", OPTIONS);
    await screen.findByRole("button", { name: /^1 problem to fix: Module options/ });
    const control = document.querySelector<HTMLElement>('[data-field="module_options"]');
    await waitFor(() => expect(control).toHaveFocus());
    expect(control).toHaveAttribute("aria-invalid", "true");
    expect(control).toHaveAccessibleDescription(
      expect.stringContaining("Module options · Relative value mode: is required."),
    );
    expect(screen.getByRole("button", { name: /^Module options\b/u })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("keeps an assumptions refusal in the notice when the pathway runs none of the pinned modules", async () => {
    await reviewOn(
      "Lite credit assessment",
      "assumptions.cp4c.ev_multiple: must be 99.99 or less.",
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("EV multiple: must be 99.99");
    expect(document.querySelector('[aria-invalid="true"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /problem to fix/ })).toBeNull();
  });

  it("opens Valuation and peers for a valuation refusal", async () => {
    await reviewOn("Deep credit assessment", "valuation.user_multiple.value: is required.");
    await screen.findByRole("button", { name: /^1 problem to fix: Valuation and peers/ });
    const control = document.querySelector<HTMLElement>('[data-field="valuation"]');
    await waitFor(() => expect(control).toHaveFocus());
    expect(control).toHaveAttribute("aria-invalid", "true");
    expect(control).toHaveAccessibleDescription(
      expect.stringContaining(
        "Valuation and peers · Your own multiple · Multiple (x): is required.",
      ),
    );
    expect(screen.getByRole("button", { name: /^Valuation and peers\b/u })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("shows a legal documents refusal on the Legal documents select", async () => {
    await reviewOn("Deep credit assessment", "attachments.legal_documents: is required.");
    await screen.findByRole("button", { name: /^1 problem to fix:/ });
    const select = screen.getByLabelText("Legal documents");
    await waitFor(() => expect(select).toHaveFocus());
    expect(select).toHaveAttribute("aria-invalid", "true");
    expect(select).toHaveAttribute("data-field", "legal_documents");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    fireEvent.change(select, { target: { value: "executed" } });
    expect(select).not.toHaveAttribute("aria-invalid");
  });
});

describe("the step each refusable control is drawn on", () => {
  async function toStep(step: "documents" | "context") {
    testingFetch({ ...plan, cap: "50" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    if (step === "documents") return;
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: "Deep credit assessment" }));
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
    await screen.findByRole("heading", { name: "More context" });
  }
  const marked = (field: string) => document.querySelector(`[data-field="${field}"]`);

  it("draws the issuer name on Documents", async () => {
    await toStep("documents");
    expect(marked("issuer_name")).not.toBeNull();
    expect(stepOfField("issuer_name")).toBe("documents");
  });

  it.each([
    "cutoff",
    "legal_documents",
    "deal_terms",
    "quotes",
    "ratings",
    "research_questions",
    "valuation",
    "assumptions",
    "module_options",
  ] as const)("draws %s on Context", async (field) => {
    await toStep("context");
    expect(marked(field)).not.toBeNull();
    expect(stepOfField(field)).toBe("context");
  });
});

describe("connected run start: module choices sent", () => {
  const summaryBodies = (fetchMock: ReturnType<typeof testingFetch>) =>
    fetchMock.mock.calls
      .filter(([path]) => path.endsWith("/summary"))
      .map(
        ([, init]) =>
          JSON.parse(typeof init?.body === "string" ? init.body : "null") as {
            modules: string[];
            level: string;
            max_turns: number;
            model: string;
            effort: string;
          },
      );

  it("R1 a Basic run sends no modules after a module choice made at Advanced", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Relative Value/ }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    openModelAndModules();
    fireEvent.click(await screen.findByRole("checkbox", { name: moduleName("CP-3D") }));
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "basic");
    advanceToContext();
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(summaryBodies(fetchMock)[0]).toMatchObject({
      modules: [],
      level: "basic",
      max_turns: 32,
      model: "gpt",
      effort: "balanced",
    });
  });

  const earningsPeriods = () => {
    fireEvent.change(screen.getByLabelText(/^Current period/), { target: { value: "q3-2026" } });
    fireEvent.change(screen.getByLabelText(/^Prior period/), { target: { value: "q2-2026" } });
  };

  const kept = (pathway: RegExp, left: string, expected: string[]) => async () => {
    const fetchMock = testingFetch({
      ...plan,
      cap: "20",
      items: [
        {
          id: `${left}:declared`,
          scope: left,
          outcome: "will_refuse",
          reason: "Expected to refuse.",
          fix: FIX,
          inherited_from: [],
        },
      ] as never,
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: pathway }));
    advanceToContext();
    if (left === "CP-1D") earningsPeriods();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: "How to lift it" }));
    fireEvent.click(await screen.findByRole("button", { name: `Leave out ${moduleName(left)}` }));
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await screen.findByText(`Left out: ${moduleName(left)}`);
    expect(summaryBodies(fetchMock).at(-1)?.modules).toEqual(expected);
  };

  it(
    "R2a Earnings Update leaves CP-1D out and keeps the forecast",
    kept(/Earnings Update/, "CP-1D", [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-1B",
      "CP-DR",
      "CP-NEWS",
      "CP-2E",
      "CP-5",
    ]),
  );
  it(
    "R2b Relative Value leaves CP-3D out and keeps the forecast",
    kept(/Relative Value/, "CP-3D", [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1C",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2D",
      "CP-2E",
      "CP-3",
      "CP-3C",
      "CP-5",
    ]),
  );
  it(
    "R2c Portfolio Decision leaves CP-6 out and keeps the forecast",
    kept(/Portfolio Decision/, "CP-6", [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2E",
      "CP-3",
      "CP-5",
    ]),
  );

  it("R4 an Advanced choice on Earnings Update ends with CP-MODEL and holds no unticked code", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Earnings Update/ }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    earningsPeriods();
    openModelAndModules();
    fireEvent.click(await screen.findByRole("checkbox", { name: moduleName("CP-1D") }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const sent = summaryBodies(fetchMock)[0]?.modules ?? [];
    expect(sent.filter((code) => code === "CP-MODEL")).toHaveLength(1);
    expect(sent).not.toContain("CP-1D");
  });

  it("R10 the review's Leave out never names the forecast the run keeps", async () => {
    const fetchMock = testingFetch({
      ...plan,
      cap: "20",
      items: [
        {
          id: "CP-1D:declared",
          scope: "CP-1D",
          outcome: "will_refuse",
          reason: "Expected to refuse.",
          fix: FIX,
          inherited_from: [],
        },
      ] as never,
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Earnings Update/ }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    earningsPeriods();
    openModelAndModules();
    fireEvent.click(await screen.findByRole("checkbox", { name: moduleName("CP-2E") }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    fireEvent.click(await screen.findByRole("button", { name: "How to lift it" }));
    const leave = await screen.findByRole("button", { name: /^Leave out / });
    expect(leave).toHaveAccessibleName("Leave out Earnings quality");
    expect(screen.queryByText(/Cash flow model/)).toBeNull();
    fireEvent.click(leave);
    fireEvent.click(await screen.findByRole("button", { name: "Review run" }));
    await screen.findByText("Left out: Earnings quality, Rates, FX & hedging");
    expect(summaryBodies(fetchMock).at(-1)?.modules).toEqual([
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-1B",
      "CP-DR",
      "CP-NEWS",
      "CP-5",
    ]);
  });

  it("R7 a prior run's page list carries over as the page list", () => {
    const pathway = "relative_value";
    const prior = {
      issuer_id: "x",
      issuer_name: "X",
      context: { ...context, run: { ...context.run, pathway } },
      files: [],
      level: "advanced",
      modules: pathwayModules(pathway).filter((code) => code !== "CP-3D"),
      max_turns: 32,
    };
    expect(carriedModules(prior as never)).toEqual(
      pathwayModules(pathway).filter((code) => code !== "CP-3D"),
    );
    expect(carriedModules({ ...prior, modules: ["CP-NOPE"] })).toEqual([]);
  });

  it("S8 the review sheet counts and lists the service's plan without CP-MODEL", async () => {
    testingFetch({
      ...plan,
      cap: "20",
      modules: ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-2E", "CP-MODEL", "CP-1D", "CP-5"],
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Earnings Update/ }));
    advanceToContext();
    earningsPeriods();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    fireEvent.click(screen.getByText("Everything Submit sends"));
    expect(screen.getByText("Modules (8)")).toBeVisible();
    expect(screen.queryByText(/Cash flow model/)).toBeNull();
  });

  it("L1 a carried list holding no drawn module carries nothing", () => {
    const prior = {
      issuer_id: "x",
      issuer_name: "X",
      context: { ...context, run: { ...context.run, pathway: "credit_snapshot" } },
      files: [],
      level: "advanced",
      modules: ["CP-MODEL"],
      max_turns: 32,
    };
    expect(carriedModules(prior as never)).toEqual([]);
  });

  it("S7 a carried list gains CP-MODEL only where the carried pathway's preset holds it", () => {
    const prior = (pathway: string, modules: string[]) =>
      ({
        issuer_id: "x",
        issuer_name: "X",
        context: { ...context, run: { ...context.run, pathway } },
        files: [],
        level: "advanced",
        modules,
        max_turns: 32,
      }) as never;
    expect(carriedModules(prior("credit_snapshot", ["CP-0"]))).toEqual(["CP-0", "CP-MODEL"]);
    expect(carriedModules(prior("lite_credit_assessment", ["CP-0", "CP-1"]))).toEqual([
      "CP-0",
      "CP-1",
    ]);
    expect(carriedModules(prior("relative_value", ["CP-0", "CP-1A"]))).toEqual([]);
    expect(carriedModules(prior("relative_value", []))).toEqual([]);
  });

  it.each([
    "Earnings Update",
    "Relative Value",
    "Portfolio Decision",
    "Full credit assessment",
    "Deep credit assessment",
  ])("S3 %s draws no Cash flow model checkbox", async (name) => {
    testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: new RegExp(name) }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    if (name === "Earnings Update") earningsPeriods();
    openModelAndModules();
    expect(screen.queryByRole("checkbox", { name: "Cash flow model" })).toBeNull();
    if (name === "Relative Value" || name === "Portfolio Decision") {
      expect(screen.queryByRole("checkbox", { name: "Business & governance" })).toBeNull();
    }
    fireEvent.click(screen.getByRole("button", { name: /^For the research\b/u, expanded: false }));
    fireEvent.click(await screen.findByRole("button", { name: "Add research question" }));
    const focus = await screen.findByLabelText("Focus module");
    expect(within(focus).queryByText("Cash flow model")).toBeNull();
  });

  it("S4 the pathway cards count the modules without CP-MODEL", async () => {
    testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    const counts: Record<string, string> = {
      "Deep credit assessment": "21 base modules",
      "Relative Value": "12 base modules",
      "Portfolio Decision": "9 base modules",
      "Full credit assessment": "18 base modules",
      "Earnings Update": "9 base modules",
      "Lite credit assessment": "10 base modules",
    };
    for (const [name, text] of Object.entries(counts)) {
      const card = screen.getByRole("radio", { name: new RegExp(name) }).closest("label");
      expect(card).not.toBeNull();
      expect(within(card as HTMLElement).getByText(text, { exact: true })).toBeVisible();
    }
  });

  it("S5 the last drawn module stays ticked and the run sends it with CP-MODEL", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: /Earnings Update/ }));
    chooseControl("Run form level", "advanced");
    advanceToContext();
    earningsPeriods();
    openModelAndModules();
    const drawn = pathwayModules("earnings_update").filter((code) => code !== "CP-MODEL");
    for (const code of drawn.slice(1)) {
      fireEvent.click(await screen.findByRole("checkbox", { name: moduleName(code) }));
    }
    const [first] = drawn;
    const last = await screen.findByRole("checkbox", { name: moduleName(first ?? "") });
    expect(last).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(summaryBodies(fetchMock)[0]?.modules).toEqual([first, "CP-MODEL"]);
  });
});
