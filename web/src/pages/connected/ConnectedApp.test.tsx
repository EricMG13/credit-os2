import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";
import { chooseControl, controlValue } from "./start/testControls";
import {
  scrollIntoView,
  context,
  submissionCaps,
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
  confirmSynthetic,
  sentSummary,
  cascade,
} from "./ConnectedApp.support";

function openSection(name: RegExp) {
  const closed = screen.queryByRole("button", { name, expanded: false });
  if (closed) fireEvent.click(closed);
}

async function reviewSheet(
  summary: Parameters<typeof testingFetch>[0],
  mode: "live" | "synthetic" = "synthetic",
) {
  testingFetch(
    summary,
    undefined,
    mode === "live"
      ? {
          "/connected/context": {
            ...context,
            run: { ...context.run, case_kind: "public" },
            submission_caps_usd: submissionCaps,
          },
        }
      : {},
  );
  render(<ConnectedApp path="/start" mode={mode} />);
  await review();
  await screen.findByRole("button", { name: /^Submit/ });
  fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
  return screen.getByRole("region", { name: "What will run" });
}

describe("connected run start", () => {
  it("has four steps and no approval before the review", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    const steps = within(screen.getByRole("list", { name: "Steps in this run" }));
    expect(steps.getAllByRole("listitem")).toHaveLength(4);
    expect(screen.getByText("Step 1 of 4 · Documents")).toBeInTheDocument();
    await advanceToPurpose();
    expect(screen.queryByRole("button", { name: "Approve summary" })).toBeNull();
    advanceToContext();
    expect(screen.getByRole("heading", { name: "More context" })).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Approve summary" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Go back to More context" })).toBeNull();
    const back = screen.getByRole("button", { name: "Go back to Documents" });
    back.focus();
    fireEvent.click(back);
    expect(screen.getByRole("heading", { name: "Documents" })).toHaveFocus();
  });

  it("opens the folder input and adds its files to the intake", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    const folder = await screen.findByLabelText<HTMLInputElement>("Document folder");
    const click = vi.spyOn(folder, "click");
    fireEvent.click(screen.getByRole("button", { name: "Choose a folder" }));
    expect(click).toHaveBeenCalledOnce();
    fireEvent.change(folder, { target: { files: [file] } });
    expect(screen.getByText(file.name)).toBeInTheDocument();
    expect(folder.value).toBe("");
  });

  it("accepts a drop, displays actual reading progress, and keeps confirmation local", async () => {
    const fetchMock = testingFetch();
    const { container } = render(<ConnectedApp path="/start" mode="synthetic" />);
    const issuer = await screen.findByLabelText("Issuer name");
    fireEvent.change(issuer, { target: { value: "Synthetic Générale" } });
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    typeName();
    const action = screen.getByRole("button", { name: "Continue to purpose" });
    expect(action).toBeDisabled();
    expect(
      within(screen.getByRole("complementary", { name: "Readiness" })).queryByText(/USD/),
    ).toBeNull();
    const dropZone = container.querySelector("[data-dropzone]");
    if (!dropZone) throw new Error("Missing intake drop zone");
    fireEvent.drop(dropZone, { dataTransfer: { files: [file] } });
    expect(screen.getByText("Selected", { exact: true })).toBeInTheDocument();
    await advanceToPurpose();
    expect(screen.getByText("Documents inspected", { exact: true })).toBeInTheDocument();
    advanceToContext();
    expect(screen.getByRole("heading", { name: "More context" })).toHaveFocus();
    expect(fetchMock.mock.calls.some(([path]) => /\/(summary|submit)$/.test(path))).toBe(false);
  });

  it("sends the selected portfolio workbook with a full credit assessment", async () => {
    const fetchMock = testingFetch(plan, undefined, {
      "/connected/context": {
        ...context,
        submission_caps_usd: submissionCaps,
        attachments: { portfolio_workbook: false },
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Anything the analysis should know"), {
      target: { value: "Check the 2028 maturities.\nInclude refinancing risk." },
    });
    fireEvent.change(await screen.findByLabelText("Portfolio workbook"), {
      target: { value: file.name },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const body = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
    expect(typeof body === "string" ? JSON.parse(body) : body).toMatchObject({
      context: {
        attachments: { portfolio_workbook: true },
        research_questions: [
          { text: "Check the 2028 maturities. Include refinancing risk.", focus_module: "" },
        ],
      },
    });
  });

  it("offers Deep in Lite/Full/Deep order and selects its analytical modules", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "50" });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    const pathways = screen.getByRole("radiogroup", { name: "Pathway" });
    expect(
      within(pathways)
        .getAllByRole("radio")
        .map((radio) => radio.getAttribute("value")),
    ).toEqual([
      "lite_credit_assessment",
      "credit_snapshot",
      "deep_credit_assessment",
      "earnings_update",
      "relative_value",
      "covenant_refinancing",
      "distressed_restructuring",
      "portfolio_decision",
      "credit_screening",
    ]);
    fireEvent.click(within(pathways).getByRole("radio", { name: "Deep credit assessment" }));
    expect(
      within(screen.getByRole("complementary", { name: "Readiness" })).queryByText(/USD/),
    ).toBeNull();
    expect(screen.getByText("21 base modules", { exact: true })).toBeVisible();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    openSection(/^Model and modules\b/u);
    expect(screen.queryByRole("checkbox", { name: "Cash flow model" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Source readiness" }));
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const summaryRequest = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"));
    expect(summaryRequest?.[1]?.headers).not.toHaveProperty("X-Shown-Cap");
    const rawAnswers = summaryRequest?.[1]?.body;
    const reviewedAnswers = JSON.parse(typeof rawAnswers === "string" ? rawAnswers : "null") as {
      context: { run: { pathway: string } };
      modules: string[];
    };
    expect(reviewedAnswers.context.run.pathway).toBe("deep_credit_assessment");
    // The picker never offers the forecast; the list the page sends holds it once.
    expect(reviewedAnswers.modules.filter((code) => code === "CP-MODEL")).toHaveLength(1);
    expect(reviewedAnswers.modules).not.toContain("CP-0");
  });

  it("accepts summaries regardless of cap and never sends X-Shown-Cap", async () => {
    for (const cap of ["50", undefined]) {
      const fetchMock = testingFetch({ ...plan, cap } as typeof plan);
      render(<ConnectedApp path="/start" mode="live" />);
      await fillInputs();
      await advanceToPurpose();
      advanceToContext();
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      await screen.findByRole("button", { name: "Submit run" });
      expect(screen.queryByRole("alert")).toBeNull();
      const call = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"));
      expect(call?.[1]?.headers).not.toHaveProperty("X-Shown-Cap");
      cleanup();
    }
  });

  it("locks pathway answers while summary review is pending", async () => {
    let resolveSummary!: (response: Response) => void;
    const delayed = new Promise<Response>((resolve) => {
      resolveSummary = resolve;
    });
    const fetchMock = testingFetch(plan, undefined, {
      "/api/submissions/sub-1/summary": () => delayed,
    });
    render(<ConnectedApp path="/start" mode="live" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("button", { name: "Preparing review…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(screen.getByLabelText("Anything the analysis should know")).toBeDisabled();
    resolveSummary(Response.json(plan));
    await screen.findByRole("button", { name: "Submit run" });
    const summaryRequest = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"));
    expect(summaryRequest?.[1]?.headers).not.toHaveProperty("X-Shown-Cap");
  });

  it("uploads raw bytes, reads the files, and submits only the reviewed answers and digest", async () => {
    const fetchMock = testingFetch();
    const navigate = vi.fn();
    render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit run" });
    expect(screen.getByText("Step 4 of 4 · Review and start")).toBeInTheDocument();
    expect(screen.queryByText(/of 5/)).toBeNull();
    // The issuer notice is a second read, independent of the review's ownership check.
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.filter(([path]) => path === "/api/issuers/synthetic-generale"),
      ).toHaveLength(2);
    });
    const paths = fetchMock.mock.calls
      .map(([path]) => path)
      .filter((path) => !path.startsWith("/api/issuers/"));
    expect(paths).toEqual([
      "/connected/context",
      "/api/submissions",
      "/api/submissions/sub-1/files?name=Credit%20%26%20facts.html",
      "/api/submissions/sub-1/reading",
      "/api/submissions/sub-1/news-pack/preview",
      "/api/submissions/sub-1/reading",
      "/api/submissions/sub-1/summary",
    ]);
    expect(fetchMock.mock.calls[2]?.[1]).toMatchObject({ method: "POST", body: file });
    const previewRequest = fetchMock.mock.calls.find(([path]) =>
      path.endsWith("/news-pack/preview"),
    );
    expect(previewRequest?.[1]).toMatchObject({ method: "POST" });
    const summaryRequest = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"));
    expect(summaryRequest?.[1]?.headers).not.toHaveProperty("X-Shown-Cap");
    const rawAnswers = summaryRequest?.[1]?.body;
    expect(typeof rawAnswers).toBe("string");
    const body = JSON.parse(rawAnswers as string) as unknown;
    expect(body).toEqual({
      context: {
        // No reporting_currency: the template's USD is not sent (ruling 2026-11-16).
        run: {
          pathway: context.run.pathway,
          case_kind: context.run.case_kind,
          as_of: "2026-10-31",
          cutoff: "2026-10-31",
        },
        identity: { issuer_name: "Synthetic Générale", issuer_id: "synthetic-generale" },
      },
      modules: [],
      max_turns: 32,
      level: "basic",
      model: "gpt",
      effort: "balanced",
      submitted_by: "Ana L",
    });
    expect(submit).toBeDisabled();
    approve();
    await confirmSynthetic(submit);
    const rawSubmit = fetchMock.mock.calls.find(([path]) => path.endsWith("/submit"))?.[1]?.body;
    expect(typeof rawSubmit).toBe("string");
    expect(JSON.parse(rawSubmit as string)).toEqual({
      answers: body,
      digest: plan.digest,
    });
    await vi.waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/test-run");
    });
  });

  it("writes listed equity from the equity ticker: a cleared ticker is sent as unlisted", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    const ticker = screen.getByLabelText("Equity ticker");
    fireEvent.change(ticker, { target: { value: "ABC" } });
    fireEvent.change(ticker, { target: { value: "" } });

    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });

    const summaryCall = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"));
    expect(summaryCall).toBeDefined();
    const answers = JSON.parse(summaryCall?.[1]?.body as string) as {
      context: { identity: Record<string, unknown> };
    };
    expect(answers.context.identity).toMatchObject({ listed_equity: false, ticker: "" });
  });

  it.each([400, 404])(
    "requires fresh review when the service rejects approval with %s",
    async (status) => {
      const response = Response.json({ error: "Approval no longer current" }, { status });
      const fetchMock = testingFetch(plan, response);
      const navigate = vi.fn();
      render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
      await review();
      const submit = await screen.findByRole("button", { name: "Submit run" });
      approve();
      await confirmSynthetic(submit);
      expect(await screen.findByRole("alert")).toHaveTextContent("Review the run again");
      expect(screen.queryByRole("button", { name: "Submit run" })).toBeNull();
      expect(navigate).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      expect(await screen.findByRole("button", { name: "Submit run" })).toBeDisabled();
      expect(fetchMock.mock.calls.filter(([path]) => path === "/api/submissions")).toHaveLength(
        status === 404 ? 2 : 1,
      );
    },
  );

  const refusedId = (id: string, holder: string) =>
    `Issuer ID "${id}" is filed under the name "${holder}", not "Synthetic Générale". If that is this issuer under another name, type that name; otherwise use another Issuer ID.`;

  it.each([
    // The refused ID is the name's usual one: the suffixed ID is offered.
    ["synthetic-generale", /^Use synthetic-generale-[0-9a-f]{8}$/],
    // A typed ID that is not the usual one, the usual one being free: the usual ID is offered.
    ["legacy-id", /^Use synthetic-generale$/],
  ])(
    "a refusal of Issuer ID %s at Submit clears the review and shows it on the field with its offer",
    async (id, offerName) => {
      const response = Response.json({ error: refusedId(id, "Other Co") }, { status: 400 });
      testingFetch(plan, response);
      const navigate = vi.fn();
      render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
      await review();
      const submit = await screen.findByRole("button", { name: "Submit run" });
      approve();
      await confirmSynthetic(submit);
      expect(
        await screen.findByText(
          new RegExp(
            `^Issuer ID ${id} is filed under the name "Other Co"\\. If that is this issuer`,
          ),
        ),
      ).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Submit run" })).toBeNull();
      expect(screen.getByRole("heading", { name: "Documents" })).toBeInTheDocument();
      expect(screen.getByLabelText("Issuer ID", { exact: true })).toHaveAttribute(
        "aria-invalid",
        "true",
      );
      expect(screen.getByRole("button", { name: offerName })).toBeInTheDocument();
      expect(screen.queryByText(/different issuer/)).toBeNull();
      expect(navigate).not.toHaveBeenCalled();
    },
  );

  it("tells the reader on the review sheet why a suffixed Issuer ID was used, saying only what is known", async () => {
    testingFetch(plan, undefined, {
      "/api/issuers/synthetic-generale": {
        latest_run: "r1",
        runs: 1,
        latest_as_of: "2026-01-01",
        issuer_name: "Other Co",
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    expect(
      screen.getByText(
        /^Issuer ID synthetic-generale-[0-9a-f]{8} was used for this run because synthetic-generale is filed under the name "Other Co"\. If that is this issuer under another name, type that name\.$/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/different issuer\./)).toBeNull();
  });

  it("U20-05 retries an uncertain submission with the same stored answers and digest", async () => {
    let attempts = 0;
    const fetchMock = testingFetch(plan, () => {
      attempts += 1;
      return attempts === 1
        ? Response.json({ error: "Connection lost" }, { status: 500 })
        : Response.json({ run: "test-run", status: "queued" });
    });
    const navigate = vi.fn();
    render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit run" });
    const approval = screen.getByRole("checkbox", { name: /Approve: I have read this summary/u });
    expect(approval).not.toBeChecked();
    expect(submit).toBeDisabled();
    approve();

    fireEvent.click(submit);
    const first = await screen.findByRole("dialog", { name: "Start a no-cost test?" });
    expect(within(first).getByText("Synthetic Générale", { exact: true })).toBeVisible();
    expect(within(first).getByText(/makes no paid provider calls/u)).toBeVisible();
    expect(attempts).toBe(0);
    fireEvent.click(within(first).getByRole("button", { name: "Start no-cost test" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Submitting again is safe");
    await waitFor(() => expect(first).not.toBeInTheDocument());
    expect(approval).toBeChecked();
    expect(approval).toBeDisabled();
    expect(navigate).not.toHaveBeenCalled();
    openSection(/^Everything Submit sends\b/u);
    expect(screen.getByRole("button", { name: "Edit issuer and documents" })).toBeDisabled();
    const retryIntent = /\b(?:retry|resend|submit again|try again|repeat (?:the )?submission)\b/iu;
    const retryTrigger = { name: /\b(?:submit run|retry|resend|submit again|try again)\b/iu };
    fireEvent.click(screen.getByRole("button", retryTrigger));
    const reopened = await screen.findByRole("dialog");
    const retry = within(reopened);
    expect(retry.getByRole("heading")).toHaveTextContent(retryIntent);
    expect(reopened).toHaveTextContent(/\bno-cost\b|\bno paid provider calls\b/iu);
    expect(retry.getByText("Synthetic Générale", { exact: true })).toBeVisible();
    expect(retry.getByText("2026-10-31", { exact: true })).toBeVisible();
    expect(reopened).toHaveTextContent(
      /\b(?:may|might)\b[^.!?]*\b(?:started|queued|exist)\b|\b(?:cannot|can't|could not) (?:tell|confirm|know) whether\b/iu,
    );
    expect(reopened).toHaveTextContent(
      /\b(?:same|existing|original) (?:approved )?(?:approval|draft|submission|summary)\b|\b(?:draft|submission|summary) you (?:already )?approved\b/iu,
    );
    expect(reopened).not.toHaveTextContent(
      /\b(?:first|initial|previous) (?:attempt|run|test) (?:did not|didn't|never) start\b/iu,
    );
    const retryAction = { name: retryIntent };
    expect(retry.getByRole("button", retryAction)).toBeEnabled();
    expect(attempts).toBe(1);

    fireEvent.click(retry.getByRole("button", { name: /^Cancel$/u }));
    await waitFor(() => expect(reopened).not.toBeInTheDocument());
    expect(attempts).toBe(1);
    expect(approval).toBeChecked();
    expect(approval).toBeDisabled();
    expect(navigate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", retryTrigger));
    const confirmRetry = within(await screen.findByRole("dialog"));
    expect(attempts).toBe(1);
    fireEvent.click(confirmRetry.getByRole("button", retryAction));
    await vi.waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/test-run");
    });
    const requests = fetchMock.mock.calls.filter(([path]) => path.endsWith("/submit"));
    expect(requests).toHaveLength(2);
    expect(requests[0]).toEqual(requests[1]);
    expect(requests[0]?.[1]?.headers).not.toHaveProperty("X-Shown-Cap");
    expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/summary"))).toHaveLength(1);
    expect(fetchMock.mock.calls.filter(([path]) => path === "/api/submissions")).toHaveLength(1);
    expect(requests.map(([path, init]) => [path, init?.method])).toEqual([
      ["/api/submissions/sub-1/submit", "POST"],
      ["/api/submissions/sub-1/submit", "POST"],
    ]);
    const body = requests[0]?.[1]?.body;
    if (typeof body !== "string") throw new Error("Expected a JSON string request body");
    expect(JSON.parse(body)).toStrictEqual({
      answers: sentSummary(fetchMock),
      digest: "server-approved",
    });
    expect(navigate).toHaveBeenCalledOnce();
  });

  it("discards a draft when two names store as one before accepting its summary", async () => {
    const renamed = new File(["another input"], "Credit & facts (revised).html");
    const fetchMock = testingFetch(plan, undefined, {
      "/api/submissions/sub-1/files?name=Credit%20%26%20facts%20(revised).html": {
        name: file.name,
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [renamed] } });
    fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("same stored name");
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
    const remove = screen.getByRole("button", { name: "Remove Credit & facts (revised).html" });
    fireEvent.click(remove);
    const continueButton = screen.getByRole("button", { name: "Continue to purpose" });
    await vi.waitFor(() => {
      expect(continueButton).toBeEnabled();
    });
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("button", { name: "Submit run" })).toBeDisabled();
    expect(fetchMock.mock.calls.filter(([path]) => path === "/api/submissions")).toHaveLength(2);
    expect(fetchMock.mock.calls.filter(([, init]) => init?.body === file)).toHaveLength(2);
  });

  // What leaves the building is stated in its own block in the decision tile, directly above the
  // consent and Submit (screen map, Start run, Review and start P2); the sentences were in the
  // "What will run" block before.
  const costBlock = () => screen.getByRole("region", { name: "What leaves the building" });

  const liveResearchReview = (summary: Parameters<typeof testingFetch>[0]) =>
    reviewSheet(summary, "live");

  describe("web search statement", () => {
    const SENTENCE =
      "The research module will search the web. The issuer’s name and research questions go to OpenAI’s search.";

    it("states once, on the review, that the research module searches the web", async () => {
      const sheet = await liveResearchReview({ ...plan, modules: ["CP-DR"], web_search: true });
      expect(within(costBlock()).getAllByText(SENTENCE)).toHaveLength(1);
      expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
      expect(sheet).not.toHaveTextContent(/search the web/);
    });

    it("says nothing about web search when the summary says it is off", async () => {
      const sheet = await liveResearchReview({ ...plan, web_search: false });
      expect(sheet).not.toHaveTextContent(/search the web/);
      expect(costBlock()).not.toHaveTextContent(/search the web/);
    });

    it("says nothing about web search when the summary does not say", async () => {
      const sheet = await liveResearchReview(plan);
      expect(sheet).not.toHaveTextContent(/search the web/);
      expect(costBlock()).not.toHaveTextContent(/search the web/);
    });
  });

  describe("Yahoo Finance statement", () => {
    const SENTENCE =
      "The research module may read Yahoo Finance pages. Page addresses can identify the issuer’s ticker.";
    const research = { ...plan, modules: ["CP-0", "CP-DR"] };

    it("names Yahoo and the ticker once when the research module will use its lookup", async () => {
      const sheet = await liveResearchReview({ ...research, web_lookup: true, model: "claude" });
      expect(within(costBlock()).getAllByText(SENTENCE)).toHaveLength(1);
      expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
      expect(sheet).not.toHaveTextContent(/Yahoo/);
    });

    it("draws the Yahoo sentence once, directly after the OpenAI sentence", async () => {
      const openai =
        "The research module will search the web. The issuer’s name and research questions go to OpenAI’s search.";
      await liveResearchReview({
        ...research,
        web_search: true,
        web_lookup: true,
        model: "claude",
      });
      const first = within(costBlock()).getByText(openai);
      const second = within(costBlock()).getByText(SENTENCE);
      expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
      expect(first.nextElementSibling).toBe(second);
    });

    it("says nothing about Yahoo when the lookup is off", async () => {
      const sheet = await liveResearchReview({ ...research, web_lookup: false, web_search: true });
      expect(sheet).not.toHaveTextContent(/Yahoo|ticker/);
      expect(costBlock()).not.toHaveTextContent(/Yahoo|ticker/);
    });

    it("says nothing about Yahoo when the research module is left out", async () => {
      const sheet = await liveResearchReview({ ...plan, web_lookup: false });
      expect(sheet).not.toHaveTextContent(/Yahoo|ticker/);
      expect(costBlock()).not.toHaveTextContent(/Yahoo|ticker/);
    });

    it("says nothing about Yahoo when the summary does not say", async () => {
      const sheet = await liveResearchReview(research);
      expect(sheet).not.toHaveTextContent(/Yahoo|ticker/);
      expect(costBlock()).not.toHaveTextContent(/Yahoo|ticker/);
    });
  });

  it("reviews what will run in plain language with an edit link per block", async () => {
    const sheet = await reviewSheet({
      ...plan,
      modules: ["CP-0", "CP-4"],
      lookup: ["Lookup:   off: synthetic case (default); --web-lookup on forces it"],
      prior: { id: "20261116-083145-01", as_of: "2025-03-31", pathway: "credit_snapshot" },
      changes: "CP-8 compares with the credit_snapshot run (20261116-083145-01)",
    });
    expect(sheet).toHaveTextContent("Legal & covenants");
    expect(sheet).toHaveTextContent(
      "Compared with the Full credit assessment run as of 2025-03-31",
    );
    expect(sheet).toHaveTextContent("Off, because this is a synthetic case.");
    expect(sheet).not.toHaveTextContent(/CP-\d|--web-lookup|20261116-083145-01/);
    expect(screen.queryByText("Reviewed inputs")).toBeNull();
    // Below Advanced the fixed model, effort and turns are sent too, so the sheet shows them.
    expect(screen.getByText("Turns per module")).toBeInTheDocument();
    expect(screen.getByText("Model and effort")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    expect(screen.queryByRole("button", { name: "Edit inputs" })).toBeNull();
    openSection(/^Everything Submit sends\b/u);
    fireEvent.click(screen.getByRole("button", { name: "Edit purpose" }));
    expect(screen.getByRole("heading", { name: "Purpose" })).toHaveFocus();
  });

  it("D12 shows the case kind, model and effort by their option labels", async () => {
    testingFetch({ ...plan, model: "gpt", effort: "balanced" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = screen.getByRole("region", { name: "What will run" });
    expect(sheet).toHaveTextContent("Synthetic test case");
    expect(sheet).toHaveTextContent("GPT Sol · Balanced");
    expect(within(sheet).queryByText("synthetic")).toBeNull();
    expect(within(sheet).queryByText("gpt · balanced")).toBeNull();
  });

  it("L5 shows nothing for Model and effort when one of the two has no label", async () => {
    testingFetch({ ...plan, model: "gpt", effort: "turbo" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const sheet = screen.getByRole("region", { name: "What will run" });
    expect(within(sheet).getByText("Form level")).toBeInTheDocument();
    expect(within(sheet).queryByText("Model and effort")).toBeNull();
    expect(sheet).not.toHaveTextContent(/GPT Sol|turbo/);
  });

  it("D13 names the omitted report sections by title, never by id", async () => {
    const sheet = await reviewSheet({
      ...plan,
      omitted: ["liquidity-runway", "what-changed"],
      omitted_titles: ["Liquidity runway", "What changed"],
    });
    expect(sheet).toHaveTextContent("Report sections omitted · Liquidity runway, What changed");
    expect(sheet).not.toHaveTextContent(/liquidity-runway|what-changed/);
  });

  it("D14 counts the omitted report sections when the service sends no titles", async () => {
    const sheet = await reviewSheet({ ...plan, omitted: ["liquidity-runway", "what-changed"] });
    expect(sheet).toHaveTextContent("2 report sections are not produced");
    expect(sheet).not.toHaveTextContent(/liquidity-runway|what-changed/);
  });

  it("tells the analyst the earlier run used earlier methods, without its id", async () => {
    const sheet = await reviewSheet({
      ...plan,
      prior: { id: "20261116-083145-01", as_of: "2025-03-31", pathway: "credit_snapshot" },
      changes:
        "CP-8 compares with the credit_snapshot run as of 2025-03-31 (20261116-083145-01; earlier format, earlier methods)",
    });
    expect(sheet).toHaveTextContent("earlier format, earlier methods");
    expect(sheet).not.toHaveTextContent("20261116-083145-01");
  });

  it("keeps the id of an unusable earlier run out of the review", async () => {
    const sheet = await reviewSheet({
      ...plan,
      changes: "first run (not used: 20261116-083145-01: different pathway)",
    });
    expect(sheet).toHaveTextContent("An earlier run exists but could not be used for comparison.");
    expect(sheet).not.toHaveTextContent(/20261116-083145-01|not used/);
  });

  it.each(["Ana L", "Eric MG"])("keeps every keystroke in the analyst name %s", async (name) => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    const input = screen.getByLabelText<HTMLInputElement>("Your name");
    fireEvent.change(input, { target: { value: "" } });
    for (const character of name) {
      fireEvent.change(input, { target: { value: input.value + character } });
    }
    expect(input).toHaveValue(name);
    await advanceToPurpose();
  });

  it.each(["", "Eric Garcia", "eric g"])(
    "asks for a first name and initial, not %j",
    async (name) => {
      const fetchMock = testingFetch();
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await fillInputs();
      fireEvent.change(screen.getByLabelText("Your name"), { target: { value: name } });
      fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
      const field = await screen.findByLabelText("Your name");
      if (name === "") expect(field).toBeInvalid();
      else {
        expect(await screen.findByRole("alert")).toHaveTextContent(
          "Enter your name as your first name and initial, for example Eric G, or two initials, for example Eric MG.",
        );
        expect(field).toHaveAttribute("aria-invalid", "true");
        await waitFor(() => expect(field).toHaveFocus());
      }
      expect(screen.getByRole("heading", { name: "Documents" })).toBeInTheDocument();
      fireEvent.change(field, { target: { value: "Eric G" } });
      expect(field).not.toHaveAttribute("aria-invalid");
      expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
    },
  );

  it("shows a problem on its field, focuses it and clears it when fixed", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const options = await screen.findByLabelText("The agreement");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Choose the uploaded file that is the agreement.");
    expect(options).toHaveAttribute("aria-invalid", "true");
    expect(options).toHaveAccessibleDescription(/Choose the uploaded file/);
    await waitFor(() => expect(options).toHaveFocus());
    expect(scrollIntoView).toHaveBeenCalled();
    expect(
      screen.getByText("1 problem to fix: Choose the uploaded file that is the agreement."),
    ).toBeInTheDocument();
    fireEvent.change(options, { target: { value: file.name } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(options).not.toHaveAttribute("aria-invalid");
  });

  it("marks the agreement choice when none is chosen", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose the uploaded file that is the agreement.",
    );
    await waitFor(() => expect(screen.getByLabelText("The agreement")).toHaveFocus());
  });

  it("returns focus to the field from the footer problem button", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const options = await screen.findByLabelText("The agreement");
    await waitFor(() => expect(options).toHaveFocus());
    const calls = scrollIntoView.mock.calls.length;
    screen.getByLabelText("Anything the analysis should know").focus();
    fireEvent.click(
      screen.getByRole("button", {
        name: "1 problem to fix: Choose the uploaded file that is the agreement.",
      }),
    );
    await waitFor(() => expect(options).toHaveFocus());
    expect(scrollIntoView.mock.calls.length).toBeGreaterThan(calls);
  });

  it("marks an invalid control in its own state", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const options = await screen.findByLabelText("The agreement");
    await waitFor(() => expect(options).toHaveAttribute("aria-invalid", "true"));
    expect(options).toHaveClass("aria-invalid:border-error-mark");
  });

  it("clears the agreement and facility errors when their inputs change", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Market view", "primary");
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Add at least one facility");
    fireEvent.click(screen.getByRole("button", { name: "Add facility" }));
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(screen.getByLabelText("Facility ID"), { target: { value: "TL-B" } });
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the uploaded file");
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "none" } });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("sends an issuer name of only spaces back to Documents with the problem on its field", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    fireEvent.change(screen.getByLabelText("Issuer ID"), {
      target: { value: "syntheticgenerale" },
    });
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "   " } });
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter an issuer name and an issuer ID using letters a–z, digits or hyphens.",
    );
    const name = await screen.findByLabelText("Issuer name");
    expect(name).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(name).toHaveFocus());
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
  });

  it("enforces primary facility input and forwards the reviewed Advanced choices", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Dana R" } });
    await advanceToPurpose();
    chooseControl("Market view", "primary");
    chooseControl("Run form level", "advanced");
    advanceToContext();
    openSection(/^Model and modules\b/u);
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "claude" } });
    fireEvent.change(screen.getByLabelText("Reasoning effort"), { target: { value: "high" } });
    fireEvent.change(screen.getByLabelText("Turns per module"), { target: { value: "64" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Committee decision" }));
    const reviewRun = screen.getByRole("button", { name: "Review run" });
    fireEvent.click(reviewRun);
    expect(await screen.findByRole("alert")).toHaveTextContent("Add at least one facility");
    await waitFor(() => expect(screen.getByRole("button", { name: "Add facility" })).toHaveFocus());
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Add facility" }));
    fireEvent.change(screen.getByLabelText("Facility ID"), { target: { value: "TL-B" } });
    fireEvent.click(reviewRun);
    await screen.findByRole("button", { name: "Submit run" });
    expect(screen.getByText("Model and effort")).toBeInTheDocument();
    const body = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
    expect(JSON.parse(typeof body === "string" ? body : "null")).toMatchObject({
      context: { run: { run_type: "primary" }, deal_terms: [{ facility_id: "TL-B" }] },
      level: "advanced",
      model: "claude",
      effort: "high",
      max_turns: 64,
      submitted_by: "Dana R",
    });
    expect(body).not.toContain("CP-6");
  });

  it("leaves new-issue-only facility fields out of a run that is not a new issue", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Market view", "primary");
    advanceToContext();
    openSection(/^Ratings, quotes and facilities\b/u);
    fireEvent.click(screen.getByRole("button", { name: "Add facility" }));
    fireEvent.change(screen.getByLabelText("Facility ID"), { target: { value: "TL-B" } });
    fireEvent.change(screen.getByLabelText("Tenor (years)"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Market view", "secondary");
    advanceToContext();
    expect(screen.queryByLabelText("Tenor (years)")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const sent = sentSummary(fetchMock);
    const keys =
      "instrument currency size_m tenor_years talk_spread_bps_low talk_spread_bps_high talk_oid_low talk_oid_high floor_pct coupon_pct margin_bps maturity call_protection use_of_proceeds as_of provider";
    const blanks = Object.fromEntries(keys.split(" ").map((key) => [key, ""]));
    expect(sent.context.deal_terms).toEqual([{ ...blanks, facility_id: "TL-B" }]);
  });

  it("reviews an earnings update with periods and the chosen management bridge", async () => {
    const fetchMock = testingFetch({ ...plan, cap: "20" }, undefined, {
      "/connected/context": {
        ...context,
        submission_caps_usd: submissionCaps,
        attachments: {
          management_bridge: false,
          portfolio_workbook: false,
          prior_case: false,
          legal_documents: "none",
        },
      },
      "/api/submissions/sub-1/reading": {
        documents: [{ source: file.name, kind: "management_bridge" }],
        ignored: [],
        error: "",
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: "Relative Value" }));
    expect(controlValue("Market view")).toBe("secondary");
    fireEvent.click(screen.getByRole("radio", { name: "Earnings Update" }));
    expect(controlValue("Market view")).toBe("earnings");
    advanceToContext();
    expect(screen.getByLabelText(/^Current period/)).toBeRequired();
    expect(screen.getByLabelText(/^Prior period/)).toBeRequired();
    fireEvent.change(screen.getByLabelText(/^Current period/), { target: { value: "q3-2026" } });
    fireEvent.change(screen.getByLabelText(/^Prior period/), { target: { value: "q2-2026" } });
    fireEvent.change(screen.getByLabelText("Management EBITDA bridge"), {
      target: { value: file.name },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("button", { name: "Submit run" })).toBeDisabled();
    const sent = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
    expect(JSON.parse(typeof sent === "string" ? sent : "null")).toMatchObject({
      context: {
        run: {
          pathway: "earnings_update",
          run_type: "earnings",
          current_period: "q3-2026",
          prior_period: "q2-2026",
        },
        attachments: {
          management_bridge: true,
          portfolio_workbook: false,
          prior_case: false,
          legal_documents: "none",
        },
      },
    });
    expect(fetchMock.mock.calls.filter(([, options]) => options?.body === file)).toHaveLength(1);
  });

  it("copies the latest issuer inputs through inspection and into the reviewed payload", async () => {
    const fetchMock = testingFetch(plan, undefined, {
      "/api/issuers/northbridge": {
        latest_run: "latest-case",
        runs: 2,
        latest_as_of: "2026-09-30",
      },
      "/api/runs/latest-case/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "advanced",
        max_turns: 24,
        modules: ["CP-0"],
        context: { ...context, identity: { ...context.identity, sector: "Gaming" } },
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByText(/Using an earlier run as a starting point/);
    expect(screen.getByRole("link", { name: /Open source run/ })).toHaveAttribute(
      "href",
      "/run/latest-case",
    );
    expect(screen.getByLabelText("Issuer ID")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Issuer name")).toHaveValue("Northbridge");
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    typeName();
    await advanceToPurpose();
    expect(controlValue("Run form level")).toBe("advanced");
    advanceToContext();
    expect(screen.getByLabelText("Turns per module")).toHaveValue(24);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const body = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
    expect(JSON.parse(typeof body === "string" ? body : "null")).toMatchObject({
      context: {
        identity: { issuer_id: "northbridge", sector: "Gaming" },
        run: { as_of: "2026-10-31" },
      },
      max_turns: 24,
    });
    expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/carry"))).toHaveLength(1);
    expect(fetchMock.mock.calls.find(([path]) => path.endsWith("/carry"))?.[1]?.body).toBe(
      '{"run":"latest-case"}',
    );
    expect(fetchMock.mock.calls.some(([path]) => path.includes("/files?"))).toBe(false);
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
  });

  it("keeps an editable new issuer when latest-run lookup finds no earlier run", async () => {
    const fetchMock = testingFetch(plan, undefined, {
      "/api/issuers/northbridge": { latest_run: "", runs: 0, latest_as_of: "" },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    expect(await screen.findByText("No earlier run was found for this issuer.")).toBeVisible();
    expect(screen.getByLabelText("Issuer ID")).not.toHaveAttribute("readonly");
    expect(screen.getByLabelText("Issuer name")).toHaveValue("Northbridge");
    expect(
      fetchMock.mock.calls.some(([path]) => /\/(inputs|carry|summary|submit)$/.test(path)),
    ).toBe(false);
  });

  it("carries a prior run's documents and answers, with a buffer for new dates", async () => {
    const prior = {
      issuer_id: "northbridge",
      issuer_name: "Northbridge",
      level: "advanced",
      max_turns: 24,
      modules: ["CP-0"],
      context: {
        ...context,
        run: { ...context.run, as_of: "" },
        identity: { ...context.identity, sector: "Gaming" },
      },
      files: [{ name: file.name, size: file.size }],
    };
    let summaries = 0;
    const fetchMock = testingFetch(plan, undefined, {
      "/api/runs/earlier/inputs": prior,
      "/api/issuers/northbridge": {
        latest_run: "newer-case",
        runs: 2,
        latest_as_of: "2026-10-31",
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
      "/api/submissions/sub-1/summary": () =>
        Promise.resolve(
          Response.json({
            ...plan,
            items:
              ++summaries === 1
                ? [
                    {
                      id: "form:newest-document-date",
                      scope: "run",
                      outcome: "limited",
                      reason:
                        "The as-of date (2026-09-29) is before your newest document (2026-09-30).",
                    },
                  ]
                : [],
          }),
        ),
      "/api/submissions/sub-1/reading": {
        documents: [{ source: file.name, kind: "annual_report", period_end: "2026-09-30" }],
        ignored: [],
        error: "",
      },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(await screen.findByLabelText("Issuer name")).toHaveValue("Northbridge");
    expect(screen.getByLabelText("Issuer ID")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Your name")).toHaveValue("");
    expect(screen.getByLabelText("As-of date")).toHaveValue("");
    expect(await screen.findByText(/the latest is as of 2026-10-31/)).toBeVisible();
    const sourceRun = screen.getByRole("link", { name: /Open source run/ });
    expect(sourceRun).toHaveAttribute("href", "/run/earlier");
    expect(sourceRun).toHaveAttribute("target", "_blank");
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-09-29" } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    expect(screen.getByLabelText("Turns per module")).toHaveValue(24);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const limit = await screen.findByRole("checkbox", { name: "I accept this limit" });
    // The limit and its reason are decided on the review; the readiness rail names it, not why.
    expect(
      within(screen.getByRole("region", { name: "Limits to decide" })).getByText(
        /before your newest document/,
      ),
    ).toBeInTheDocument();
    const rail = screen.getByRole("complementary", { name: "Readiness" });
    expect(
      within(within(rail).getByRole("list", { name: "Carrying a limit" })).getByRole("listitem"),
    ).toHaveTextContent("Whole runLimited");
    expect(rail).not.toHaveTextContent(/before your newest document/);
    expect(screen.getByRole("checkbox", { name: /Approve:/ })).toBeDisabled();
    fireEvent.click(limit);
    expect(screen.getByRole("checkbox", { name: /Approve:/ })).toBeEnabled();
    openSection(/^Everything Submit sends\b/u);
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-09-30" } });
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("button", { name: "Submit run" })).toBeDisabled();
    const copy = fetchMock.mock.calls.filter(([path]) => path.endsWith("/carry"));
    expect(copy).toHaveLength(1);
    expect(copy[0]?.[1]?.body).toBe('{"run":"earlier"}');
    const body = fetchMock.mock.calls
      .filter(([path]) => path.endsWith("/summary"))
      .at(-1)?.[1]?.body;
    expect(JSON.parse(typeof body === "string" ? body : "null")).toMatchObject({
      context: {
        run: { as_of: "2026-09-30" },
        identity: { issuer_id: "northbridge", sector: "Gaming" },
      },
      level: "advanced",
      max_turns: 24,
      modules: ["CP-0", "CP-MODEL"],
    });
  });

  it("keeps focus and announces the result after inspecting documents", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    expect(await screen.findByRole("heading", { name: "Documents" })).not.toHaveFocus();
    expect(screen.getByText("No documents yet.")).toBeInTheDocument();
    await fillInputs();
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    expect(
      (await screen.findByText("1 document inspected, 0 ignored.")).closest("[role=status]"),
    ).not.toBeNull();
  });

  it("reads readiness as four status rows", async () => {
    testingFetch({ ...plan, items: cascade });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    const panel = within(screen.getByRole("complementary", { name: "Readiness" }));
    // The rail also lists the run's modules; the four status rows are the list "Before Submit".
    expect(
      within(panel.getByRole("list", { name: "Before Submit" })).getAllByRole("listitem"),
    ).toHaveLength(4);
    await advanceToPurpose();
    expect(
      screen.getByText(
        "Public and private cases can use host web search (Tavily) and approved public lookups; for private cases, external research blocks detected source file names and private figures before a query or URL leaves.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Advanced adds model, effort, turns per module, module selection and valuation and assumption fields.",
      ),
    ).toBeInTheDocument();
    // A card is selected on the Purpose step, so the rail reads the purpose as chosen there.
    expect(panel.getByText("Purpose chosen").closest("li")).not.toHaveTextContent("Not met");
    advanceToContext();
    expect(panel.getByText("Purpose chosen").closest("li")).not.toHaveTextContent("Not met");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    expect(panel.getByText("Decisions made").closest("li")).toHaveTextContent("0 of 1");
    expect(screen.getByText(/of 4 ready$/)).toBeInTheDocument();
  });

  it("keeps a section edited at Advanced drawn at Basic: Valuation and the assumptions groups", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    chooseControl("Run form level", "advanced");
    advanceToContext();
    fireEvent.change(screen.getByLabelText("Peer source"), { target: { value: "none" } });
    openSection(/^Scenario assumptions\b/u);
    fireEvent.click(screen.getByRole("checkbox", { name: "Pin Downside" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Purpose" });
    chooseControl("Run form level", "basic");
    advanceToContext();
    openSection(/^Ratings, quotes and facilities\b/u);
    expect(screen.getByRole("button", { name: "Add rating" })).toBeInTheDocument();
    expect(screen.getByLabelText("Peer source")).toHaveValue("none");
    openSection(/^Scenario assumptions\b/u);
    expect(screen.getByRole("checkbox", { name: "Pin Downside" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Pin Liquidity" })).not.toBeChecked();
  });

  it("draws neither Valuation nor the assumptions groups at Basic when nothing was edited", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    openSection(/^Ratings, quotes and facilities\b/u);
    expect(screen.getByRole("button", { name: "Add rating" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Peer source")).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Pin Downside" })).toBeNull();
  });

  it("passes a prior run's rows through untouched when not edited", async () => {
    const rows = [{ facility_id: "A", size_m: 500, extra: "x" }];
    const fetchMock = testingFetch(plan, undefined, {
      "/api/runs/earlier/inputs": {
        issuer_id: "northbridge",
        issuer_name: "Northbridge",
        level: "basic",
        max_turns: 32,
        modules: [],
        context: { ...context, deal_terms: rows, quotes: "not-a-list" },
        files: [{ name: file.name, size: file.size }],
      },
      "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] },
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(await screen.findByLabelText("Issuer name")).toHaveValue("Northbridge");
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    const sent = sentSummary(fetchMock);
    expect(sent.context.deal_terms).toEqual(rows);
    expect(sent.context.quotes).toBe("not-a-list");
  });

  it("shows refusals and cannot submit an unapproved draft", async () => {
    const fetchMock = testingFetch({ ...plan, error: "This context was refused", digest: "" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    expect(await screen.findByRole("alert")).toHaveTextContent("This context was refused");
    expect(screen.queryByRole("button", { name: "Submit run" })).toBeNull();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
  });

  it("shows a refusal in the screen's own labels, not a field path", async () => {
    testingFetch({
      ...plan,
      error: "assumptions.cp4c.ev_multiple: must be 99.99 or less.",
      digest: "",
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Scenario assumptions · Recovery & fulcrum · EV multiple: must be 99.99 or less.",
    );
    expect(document.body).not.toHaveTextContent("assumptions.cp4c");
  });

  it("lists identical problems as separate items; the first goes to its control", async () => {
    const one = "deal_terms[0].size_m: is required.";
    testingFetch({ ...plan, error: `${one}; ${one}; ${one}`, digest: "" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: /^1 problem to fix: Facilities and deal terms/ });
    const notice = screen.getAllByRole("alert").find((alert) => alert.querySelector("ul"));
    expect(within(notice as HTMLElement).getAllByRole("listitem")).toHaveLength(2);
  });

  it("lists several refusals that name no control inside the alert", async () => {
    testingFetch({
      ...plan,
      error: "run.as_of: is required.; identity.ticker: is required.",
      digest: "",
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    const alert = await screen.findByRole("alert");
    expect(within(alert).getAllByRole("listitem")).toHaveLength(2);
    expect(alert).toHaveTextContent("Issuer and case date · As-of date: is required.");
  });
});
