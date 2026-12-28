import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";
import { envelope, workbenchMeta } from "./workbench/invariantFixture";
import {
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
  earlierRun,
  latestRun,
} from "./ConnectedApp.support";

describe("connected run start: leaving the form without losing it (C2-002)", () => {
  const away = () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const settle = () =>
    act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 60));
    });

  // A step's history entry is pushed by a passive effect, which can run after the commit the
  // test just awaited; Back or Forward before it would move from the wrong entry.
  const atEntry = (place: string) =>
    waitFor(() => {
      expect(window.history.state).toEqual({ startRun: place });
    });

  it("gives each step its own history entry, so Back and Forward move between steps", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    await atEntry("purpose");
    window.history.back();
    expect(await screen.findByRole("heading", { name: "Documents" })).toHaveFocus();
    expect(screen.getByLabelText("Issuer name")).toHaveValue("Synthetic Générale");
    expect(screen.getByLabelText("Your name")).toHaveValue("Ana L");
    expect(screen.getByRole("list", { name: "Documents added" })).toHaveTextContent(file.name);
    await atEntry("documents");
    window.history.forward();
    expect(await screen.findByRole("heading", { name: "Purpose" })).toBeInTheDocument();
    advanceToContext();
    expect(await screen.findByRole("heading", { name: "More context" })).toBeInTheDocument();
    await atEntry("context");
    window.history.back();
    expect(await screen.findByRole("heading", { name: "Purpose" })).toBeInTheDocument();
  });

  it("gives the Previous button an entry too, so Back retraces it", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    await screen.findByRole("heading", { name: "More context" });
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await screen.findByRole("heading", { name: "Purpose" });
    await atEntry("purpose");
    window.history.back();
    expect(await screen.findByRole("heading", { name: "More context" })).toBeInTheDocument();
  });

  it("returns from the review sheet to More context with the typed note kept", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    fireEvent.change(await screen.findByLabelText("Anything the analysis should know"), {
      target: { value: "Check the 2028 maturities." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("button", { name: "Submit run" });
    await atEntry("review");
    window.history.back();
    expect(await screen.findByRole("heading", { name: "More context" })).toBeInTheDocument();
    expect(screen.getByLabelText("Anything the analysis should know")).toHaveValue(
      "Check the 2028 maturities.",
    );
    expect(screen.queryByRole("button", { name: "Submit run" })).toBeNull();
    // Forward does not rebuild a review the page no longer holds: it stays on More context.
    await atEntry("context");
    window.history.forward();
    await settle();
    expect(screen.getByRole("heading", { name: "More context" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/summary"))).toHaveLength(1);
  });

  it("passes over the entry of a review that was left by an Edit button", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends\b/u }));
    fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));
    await screen.findByRole("heading", { name: "Documents" });
    await atEntry("documents");
    window.history.back();
    expect(await screen.findByRole("heading", { name: "More context" })).toBeInTheDocument();
  });

  it("does not move Forward onto a step whose documents were changed after it", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    await atEntry("purpose");
    window.history.back();
    await screen.findByRole("heading", { name: "Documents" });
    const other = new File(["more"], "More facts.html", { type: "text/html" });
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [other] } });
    await atEntry("documents");
    window.history.forward();
    await settle();
    expect(screen.getByRole("heading", { name: "Documents" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Purpose" })).toBeNull();
  });

  it("asks before the page is left once the form holds a document or an answer, not before", async () => {
    testingFetch();
    const { unmount } = render(<ConnectedApp path="/start" mode="synthetic" />);
    await screen.findByLabelText("Issuer name");
    expect(away()).toBe(false);
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Synthetic" } });
    expect(away()).toBe(true);
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "" } });
    expect(away()).toBe(false);
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
    expect(away()).toBe(true);
    unmount();
    expect(away()).toBe(false);
  });

  const carriedOver = { "/api/submissions/sub-1/carry": { carried: [file.name], kept: [] } };

  it("keeps the reviewed draft when the analyst cancels replacing it with the latest inputs", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    try {
      testingFetch(plan, undefined, latestRun);
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await fillInputs();
      fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
      await advanceToPurpose();
      advanceToContext();
      fireEvent.change(await screen.findByLabelText("Anything the analysis should know"), {
        target: { value: "Keep the 2028 maturities in scope." },
      });
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      await screen.findByRole("button", { name: "Submit run" });
      fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends\b/u }));
      fireEvent.click(screen.getByRole("button", { name: "Edit issuer and documents" }));

      fireEvent.click(await screen.findByRole("button", { name: "Use inputs from latest run" }));
      await waitFor(() => {
        expect(confirm).toHaveBeenCalledTimes(1);
      });
      expect(screen.getByLabelText("As-of date")).toHaveValue("2026-10-31");
      expect(screen.getByRole("list", { name: "Documents added" })).toHaveTextContent(file.name);
      await advanceToPurpose();
      advanceToContext();
      expect(await screen.findByLabelText("Anything the analysis should know")).toHaveValue(
        "Keep the 2028 maturities in scope.",
      );
    } finally {
      confirm.mockRestore();
    }
  });

  it.each([
    {
      lookup: "returns 404",
      reply: () =>
        Promise.resolve(
          Response.json({ error: "The earlier run could not be found." }, { status: 404 }),
        ),
      message: /The earlier run could not be found/,
    },
    {
      lookup: "reports unusable inputs",
      reply: () =>
        Promise.resolve(
          Response.json({ ...earlierRun, error: "The earlier inputs are unavailable." }),
        ),
      message: /The earlier inputs are unavailable/,
    },
  ])(
    "keeps the inspected draft when lookup of the latest run $lookup",
    async ({ reply, message }) => {
      const fetchMock = testingFetch(plan, undefined, {
        ...latestRun,
        "/api/runs/latest-case/inputs": reply,
      });
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await fillInputs();
      fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
      fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
      await screen.findByText("1 document inspected, 0 ignored.");
      fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
      await screen.findByText(message);
      expect(screen.getByLabelText("As-of date")).toHaveValue("2026-10-31");
      await advanceToPurpose();
      expect(fetchMock.mock.calls.filter(([path]) => path === "/api/submissions")).toHaveLength(1);
    },
  );

  it("keeps files on cancel and drops them after confirming a different issuer", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    try {
      const previousFile = new File(["previous issuer"], "previous-issuer.txt");
      testingFetch(plan, undefined, { "/api/runs/earlier/inputs": earlierRun });
      render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
      await screen.findByLabelText("Issuer name");
      fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [previousFile] } });
      const reset = screen.getByRole("button", { name: "This is a different issuer" });
      fireEvent.click(reset);
      expect(screen.getByLabelText("Issuer name")).toHaveValue("Northbridge");
      expect(screen.getByText(previousFile.name)).toBeVisible();

      fireEvent.click(reset);
      expect(screen.getByLabelText("Issuer name")).toHaveValue("");
      expect(screen.queryByText(previousFile.name)).toBeNull();
      expect(screen.getByRole("button", { name: "Inspect documents" })).toBeDisabled();
    } finally {
      confirm.mockRestore();
    }
  });

  it("keeps the explanation of a suffixed issuer ID after confirmed latest-run reuse", async () => {
    const suffixedId = "northbridge-62285af1";
    testingFetch(plan, undefined, {
      "/api/issuers/northbridge": {
        latest_run: "other-company-run",
        runs: 1,
        issuer_name: "Other Co",
      },
      ["/api/issuers/" + suffixedId]: { latest_run: "latest-case", runs: 1 },
      "/api/runs/latest-case/inputs": { ...earlierRun, issuer_id: suffixedId },
      ...carriedOver,
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    try {
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await fillInputs();
      fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
      fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
      await screen.findByRole("button", { name: "This is a different issuer" });
      expect(confirm).toHaveBeenCalledTimes(1);
      typeDate();
      await advanceToPurpose();
      advanceToContext();
      fireEvent.click(screen.getByRole("button", { name: "Review run" }));
      await screen.findByRole("button", { name: "Submit run" });
      expect(
        screen.getByText(
          /northbridge-62285af1 was used for this run because northbridge is filed under the name "Other Co"/u,
        ),
      ).toBeVisible();
    } finally {
      confirm.mockRestore();
    }
  });

  it("asks once Start from this run has carried its documents, with nothing typed", async () => {
    testingFetch(plan, undefined, { "/api/runs/earlier/inputs": earlierRun, ...carriedOver });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    await screen.findByLabelText("Issuer name");
    expect(away()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    expect(await screen.findByRole("list", { name: "Documents added" })).toHaveTextContent(
      file.name,
    );
    await screen.findByText("1 document inspected, 0 ignored.");
    expect(screen.getByLabelText("Your name")).toHaveValue("");
    expect(away()).toBe(true);
  });

  it("asks once Use inputs from latest run has carried its documents, with nothing typed", async () => {
    testingFetch(plan, undefined, { ...latestRun, ...carriedOver });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByText(/Using an earlier run as a starting point/);
    // The carry lands outside act, so the commit that shows this text still has the typed name's
    // leave warning attached; React removes it when its effects run, a task later.
    await waitFor(() => {
      expect(away()).toBe(false);
    });
    fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
    await screen.findByRole("list", { name: "Documents added" });
    await screen.findByText("1 document inspected, 0 ignored.");
    expect(away()).toBe(true);
  });

  it.each([
    ["on the Purpose step", false],
    ["on and past the Purpose step", true],
  ])(
    "asks only if a purpose was chosen, once every document was taken out again: %s",
    async (_name, chosen) => {
      let held = true;
      testingFetch(plan, undefined, {
        "/api/submissions/sub-1/reading": () =>
          Promise.resolve(
            Response.json({ documents: held ? plan.documents : [], ignored: [], error: "" }),
          ),
      });
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await fillInputs();
      await advanceToPurpose();
      if (chosen) advanceToContext();
      fireEvent.click(await screen.findByRole("button", { name: "Go back to Documents" }));
      held = false;
      fireEvent.click(await screen.findByRole("button", { name: `Remove ${file.name}` }));
      await screen.findByText("No documents yet.");
      fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "" } });
      fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "" } });
      fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "" } });
      expect(away()).toBe(chosen);
    },
  );

  it("does not ask once Submit has started the run, and makes no second draft", async () => {
    const fetchMock = testingFetch();
    let askedAtNavigation: boolean | undefined;
    const navigate = vi.fn(() => {
      askedAtNavigation = away();
    });
    render(<ConnectedApp path="/start" mode="synthetic" navigate={navigate} />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit run" });
    approve();
    expect(away()).toBe(true);
    await confirmSynthetic(submit);
    await vi.waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/run/test-run");
    });
    expect(askedAtNavigation).toBe(false);
    expect(fetchMock.mock.calls.filter(([path]) => path === "/api/submissions")).toHaveLength(1);
  });

  it("sends the same answers and digest after Back and a second review", async () => {
    const fetchMock = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" navigate={vi.fn()} />);
    await review();
    await screen.findByRole("button", { name: "Submit run" });
    await atEntry("review");
    window.history.back();
    await screen.findByRole("heading", { name: "More context" });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const submit = await screen.findByRole("button", { name: "Submit run" });
    approve();
    await confirmSynthetic(submit);
    await vi.waitFor(() => {
      expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(true);
    });
    const sent = fetchMock.mock.calls.find(([path]) => path.endsWith("/submit"))?.[1]?.body;
    expect(JSON.parse(typeof sent === "string" ? sent : "null")).toMatchObject({
      digest: plan.digest,
      answers: {
        submitted_by: "Ana L",
        context: {
          identity: { issuer_name: "Synthetic Générale", issuer_id: "synthetic-generale" },
        },
      },
    });
  });
});

describe("connected run start: carrying an earlier run keeps what it recorded (C2-003)", () => {
  const recorded = (attachments?: Record<string, unknown>) => ({
    issuer_id: "northbridge",
    issuer_name: "Northbridge",
    level: "basic",
    max_turns: 32,
    modules: [],
    context: { ...context, run: { ...context.run, as_of: "" }, attachments },
    files: [{ name: file.name, size: file.size }],
  });
  const roles = {
    legal_documents: "executed",
    portfolio_workbook: true,
    management_bridge: false,
    prior_case: false,
  };
  const carried = { carried: [file.name], kept: [] as string[] };
  const latest = {
    "/api/issuers/northbridge": { latest_run: "latest-case", runs: 1, latest_as_of: "2025-03-31" },
    "/api/submissions/sub-1/carry": carried,
  };

  async function contextStepFrom(inputs: object) {
    const fetchMock = testingFetch(plan, undefined, {
      "/api/runs/earlier/inputs": inputs,
      "/api/submissions/sub-1/carry": carried,
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    await screen.findByLabelText("Issuer name");
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    await screen.findByRole("heading", { name: "More context" });
    return fetchMock;
  }

  it("opens the Legal documents choice the earlier run recorded and asks for the file again", async () => {
    const fetchMock = await contextStepFrom(recorded(roles));
    expect(screen.getByLabelText("Legal documents")).toHaveValue("executed");
    expect(screen.getByLabelText("The agreement")).toHaveValue("");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose the uploaded file that is the agreement.",
    );
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/summary"))).toBe(false);
  });

  it("says which file choices the earlier run did not record, and only those it had", async () => {
    testingFetch(plan, undefined, { "/api/runs/earlier/inputs": recorded(roles) });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(await screen.findByText(/Using an earlier run as a starting point/)).toHaveTextContent(
      "Using an earlier run as a starting point. Review the answers, enter the new dates, and inspect any documents available to reuse. " +
        "The earlier run didn’t record the files chosen for the agreement and the portfolio workbook. Choose them again in More context.",
    );
    cleanup();
    vi.unstubAllGlobals();
    testingFetch(plan, undefined, {
      "/api/runs/earlier/inputs": recorded({
        ...roles,
        legal_documents: "none",
        portfolio_workbook: false,
      }),
    });
    render(<ConnectedApp path="/start" search="?from=earlier" mode="synthetic" />);
    expect(
      await screen.findByText(/Using an earlier run as a starting point/),
    ).not.toHaveTextContent("didn’t record");
  });

  it.each([
    ["no attachments recorded", undefined, "none"],
    ["a choice the page does not offer", { ...roles, legal_documents: "signed" }, "none"],
    ["a draft agreement", { ...roles, legal_documents: "draft" }, "draft"],
  ])("applies only what was recorded: %s", async (_name, attachments, expected) => {
    await contextStepFrom(recorded(attachments));
    expect(screen.getByLabelText("Legal documents")).toHaveValue(expected);
    expect(screen.queryByLabelText("The agreement") === null).toBe(expected === "none");
  });

  it("applies the recorded choice when the latest run is carried by the button, and not after a different issuer", async () => {
    testingFetch(plan, undefined, { ...latest, "/api/runs/latest-case/inputs": recorded(roles) });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    fireEvent.change(await screen.findByLabelText("Issuer name"), {
      target: { value: "Northbridge" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByText(/Using an earlier run as a starting point/);
    typeDate();
    typeName();
    await advanceToPurpose();
    advanceToContext();
    await screen.findByRole("heading", { name: "More context" });
    expect(screen.getByLabelText("Legal documents")).toHaveValue("executed");
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    fireEvent.click(await screen.findByRole("button", { name: "This is a different issuer" }));
    expect(confirm).toHaveBeenCalledTimes(1);
    confirm.mockRestore();
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Other Issuer" } });
    fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
    await advanceToPurpose();
    advanceToContext();
    await screen.findByRole("heading", { name: "More context" });
    expect(screen.getByLabelText("Legal documents")).toHaveValue("none");
  });
});

describe("T08: run options, Submit failures and required periods", () => {
  it("says the run options could not be loaded in a fixed sentence with Try again, and no intro (C2-004)", async () => {
    let calls = 0;
    testingFetch(plan, undefined, {
      "/connected/context": () => {
        calls += 1;
        return Promise.resolve(
          calls === 1
            ? Response.json({ error: "boom: internal" }, { status: 500 })
            : Response.json({ ...context, submission_caps_usd: submissionCaps }),
        );
      },
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The run options could not be loaded");
    expect(alert).not.toHaveTextContent("boom");
    expect(screen.queryByRole("heading", { name: "Documents" })).toBeNull();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Issuer name")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Documents" })).toBeInTheDocument();
  });

  it("draws a skeleton, not a sentence, while the run options load (C2-004)", () => {
    testingFetch(plan, undefined, { "/connected/context": () => new Promise<Response>(() => {}) });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    expect(screen.queryByText("Loading run options…")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Documents" })).toBeNull();
    expect(screen.getByRole("status", { name: "Loading run options" })).toBeInTheDocument();
  });

  it.each([
    [
      400,
      "documents or answers changed after approval",
      "Documents or answers changed after approval.",
    ],
    [
      404,
      "unknown submission",
      "This draft is unavailable and may have expired. Your answers and selected documents are still here. Continue the form or review the run again to create a new draft and re-upload the documents.",
    ],
  ])(
    "writes a refused Submit (%i) as capitalised sentences (C2-006)",
    async (status, error, text) => {
      testingFetch(plan, Response.json({ error }, { status }));
      render(<ConnectedApp path="/start" mode="synthetic" />);
      await review();
      const submit = await screen.findByRole("button", { name: "Submit run" });
      approve();
      await confirmSynthetic(submit);
      expect(await screen.findByRole("alert")).toHaveTextContent(
        `${text} Review the run again before submitting.`,
      );
    },
  );

  it("draws a lost Submit beside the Submit button and does not claim nothing was started (J2-013, C2-006)", async () => {
    testingFetch(plan, () => {
      throw new TypeError("Failed to fetch");
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    const submit = await screen.findByRole("button", { name: "Submit run" });
    approve();
    await confirmSynthetic(submit);
    const alert = await screen.findByRole("alert");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(alert.nextElementSibling).toContainElement(submit);
    expect(alert).toHaveTextContent(
      "The page lost contact with the service, so it cannot tell whether the run started. Submitting again is safe. The service starts one run for this approval and returns that run if it already exists.",
    );
    expect(alert.textContent).not.toMatch(/try again|Failed to fetch/i);
  });

  it("marks Current period and Prior period required for Earnings Update and reports them in the page (J1-004)", async () => {
    testingFetch({ ...plan, cap: "20" });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    fireEvent.click(screen.getByRole("radio", { name: "Earnings Update" }));
    advanceToContext();
    expect(screen.getByText(/^Current period and Prior period are required/)).toBeInTheDocument();
    expect(screen.queryByText(/^Optional\. You can continue/)).toBeNull();
    expect(screen.getByLabelText("Current period (required)")).not.toHaveAttribute("required");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.map((alert) => alert.textContent)).toEqual([
      "Current period is required for Earnings Update.",
      "Prior period is required for Earnings Update.",
    ]);
    expect(screen.getByLabelText("Current period (required)")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(screen.getByLabelText("Prior period (required)")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    fireEvent.change(screen.getByLabelText("Current period (required)"), {
      target: { value: "q3-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Prior period is required for Earnings Update.",
    );
  });

  it("keeps the Optional step text on a pathway with no required periods (J1-004)", async () => {
    testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    await advanceToPurpose();
    advanceToContext();
    expect(screen.getByText(/^Optional\. You can continue/)).toBeInTheDocument();
    expect(screen.getByLabelText("Current period")).not.toBeRequired();
  });
});

describe("unified CleanShell across connected routes", () => {
  it.each([
    ["/coverage", null, "No published runs yet", "Coverage"],
    [
      "/report/northbridge-2026",
      { catalogue: { real: [] }, workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] } },
      "No report was published for this run.",
      "Library",
    ],
  ] as const)(
    "keeps the shell's keyboard navigation, density and scrolling on %s",
    async (path, response, settledText, area) => {
      vi.stubGlobal(
        "fetch",
        vi.fn((address: string) => {
          if (address === "/connected/coverage/meta")
            return Promise.resolve(envelope(workbenchMeta));
          if (address === "/connected/coverage/query")
            return Promise.resolve(
              envelope({
                rows: [],
                totalCount: 0,
                excludedCounts: { unverified: 0, preview: 0, missing: 0 },
              }),
            );
          if (address === "/connected/snapshot?run=northbridge-2026")
            return Promise.resolve(Response.json(response));
          return Promise.resolve(new Response(null, { status: 404 }));
        }),
      );
      render(<ConnectedApp path={path} mode="synthetic" />);
      expect(await screen.findByText(settledText, {}, { timeout: 10_000 })).toBeVisible();
      const banner = within(screen.getByRole("banner"));
      expect(
        banner.getByRole("button", {
          name: "Search, open command palette",
        }),
      ).toBeVisible();
      expect(banner.queryByRole("button", { name: "Compact" })).toBeNull();
      const rail = within(screen.getByRole("navigation", { name: "Areas" }));
      expect(rail.getByRole("link", { name: area })).toHaveAttribute("aria-current", "page");
      expect(screen.getByRole("main")).toHaveClass("cs-main");
      fireEvent.click(rail.getByRole("button", { name: "Account menu" }));
      expect(screen.getByRole("button", { name: "Compact" })).toBeVisible();
    },
    12_000,
  );
});
