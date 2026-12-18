import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { StartRun } from "../StartRun";
import { setUpConnectedPage } from "./connectedTesting";

setUpConnectedPage();

const context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
};
const caps = { credit_snapshot: "30", lite_credit_assessment: "20", deep_credit_assessment: "50" };

function page(runAccess: unknown, profile = "reader") {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      calls.push(path);
      if (path === "/connected/context") {
        const answer = { ...context, submission_caps_usd: caps };
        return Promise.resolve(
          Response.json(runAccess === undefined ? answer : { ...answer, run_access: runAccess }),
        );
      }
      if (path === "/auth/me")
        return Promise.resolve(
          Response.json({ account: { id: 1, display_name: "Casey R", profile_type: profile } }),
        );
      if (path === "/api/reference-portfolios")
        return Promise.resolve(
          Response.json({
            portfolios: [
              {
                key: "clo",
                name: "CLO",
                as_of: null,
                stored_at: "2026-11-25",
                positions: 0,
                failure: null,
                error: null,
                fetchable: false,
              },
              {
                key: "lvln",
                name: "LVLN",
                as_of: "2026-11-25",
                stored_at: "2026-11-25",
                positions: 1,
                failure: null,
                error: null,
                fetchable: true,
              },
              {
                key: "jnk",
                name: "JNK",
                as_of: "2026-11-25",
                stored_at: "2026-11-25",
                positions: 1,
                failure: null,
                error: null,
                fetchable: true,
              },
            ],
          }),
        );
      if (path.startsWith("/api/issuers/"))
        return Promise.resolve(Response.json({ latest_run: "", runs: 0, latest_as_of: "" }));
      if (path === "/api/submissions" && calls.length)
        return Promise.resolve(Response.json({ id: "draft" }));
      if (path === "/api/submissions/draft/files?name=annual.txt")
        return Promise.resolve(Response.json({ name: "annual.txt" }));
      if (path === "/api/submissions/draft/reading")
        return Promise.resolve(
          Response.json({
            documents: [{ source: "annual.txt", kind: "annual_report" }],
            ignored: [],
            error: "",
          }),
        );
      throw new Error(`Unexpected request ${path}`);
    }),
  );
  render(<ConnectedApp path="/start" mode="live" signIn />);
  return calls;
}

afterEach(cleanup);

it("shows a Reader the Start a run page without mounting any preparation requests", async () => {
  const calls = page({ can_prepare: false, analyst_name: null });

  expect(await screen.findByRole("heading", { level: 1, name: "Start a run" })).toBeVisible();
  expect(
    await screen.findByText(
      "You can read issuer reports and view run setup. Preparing and submitting a run requires Analyst or Admin access.",
    ),
  ).toBeVisible();
  expect(
    screen
      .getAllByRole("link", { name: "Account & settings" })
      .some((link) => link.getAttribute("href") === "/settings"),
  ).toBe(true);
  expect(screen.queryByLabelText("Documents")).toBeNull();
  expect(screen.queryByRole("button", { name: "Continue to purpose" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Submit/ })).toBeNull();
  await waitFor(() => {
    expect(calls).toContain("/auth/me");
  });
  expect(calls).toEqual(expect.arrayContaining(["/connected/context", "/auth/me"]));
  expect(calls).not.toContain("/api/submissions");
  expect(calls).not.toContain("/api/reference-portfolios");
  expect(calls.some((path) => path.includes("/ensure"))).toBe(false);
});

it("U20-01 gives a Reader the page for reading reports, not just a link to account settings", async () => {
  page({ can_prepare: false, analyst_name: null });
  const card = (await screen.findByText(/Preparing and submitting a run requires/u)).closest(
    "div",
  ) as HTMLElement;
  // The way a Reader can actually go: the issuer library, which is the app's home.
  expect(
    within(card)
      .getAllByRole("link")
      .some((link) => link.getAttribute("href") === "/"),
  ).toBe(true);
  expect(
    within(card)
      .getAllByRole("link")
      .some((link) => link.getAttribute("href") === "/settings"),
  ).toBe(true);
});

it("reads the new run access on the next page load before mounting intake", async () => {
  const analystCalls = page({ can_prepare: true, analyst_name: "Casey R" }, "analyst");
  expect(await screen.findByLabelText("Documents")).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "Account menu" }));
  expect(await screen.findByRole("button", { name: "Casey R · Analyst" })).toBeVisible();
  expect(analystCalls.filter((path) => path === "/connected/context")).toHaveLength(1);
  expect(analystCalls).not.toContain("/api/submissions");
  cleanup();

  const readerCalls = page({ can_prepare: false, analyst_name: null });
  expect(await screen.findByText(/Preparing and submitting a run requires/)).toBeVisible();
  expect(screen.queryByLabelText("Documents")).toBeNull();
  expect(readerCalls).not.toContain("/api/reference-portfolios");
});

it("lets an Analyst without a canonical name prepare files but refuses review before summary", async () => {
  const calls = page({ can_prepare: true, analyst_name: null }, "analyst");

  expect(
    await screen.findByText("An Admin must set your analyst name before you can review a run."),
  ).toBeVisible();
  expect(screen.queryByLabelText("Your name")).toBeNull();
  fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), {
    target: { files: [new File(["annual"], "annual.txt", { type: "text/plain" })] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  expect(calls).toContain("/api/submissions");
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "An Admin must set your analyst name before you can review a run.",
  );
  expect(calls.some((path) => path.endsWith("/summary"))).toBe(false);
  expect(calls.some((path) => path.endsWith("/submit"))).toBe(false);
});

function signedSummaryPage(summary: Record<string, unknown>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  const standing = {
    portfolios: [
      {
        key: "clo",
        name: "CLO",
        as_of: null,
        stored_at: "2026-11-25",
        positions: 0,
        failure: null,
        error: null,
        fetchable: false,
      },
      {
        key: "lvln",
        name: "LVLN",
        as_of: "2026-11-25",
        stored_at: "2026-11-25",
        positions: 1,
        failure: null,
        error: null,
        fetchable: true,
      },
      {
        key: "jnk",
        name: "JNK",
        as_of: "2026-11-25",
        stored_at: "2026-11-25",
        positions: 1,
        failure: null,
        error: null,
        fetchable: true,
      },
    ],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      calls.push({ path, init });
      if (path === "/connected/context")
        return Promise.resolve(
          Response.json({
            ...context,
            submission_caps_usd: caps,
            run_access: { can_prepare: true, analyst_name: "Eric G" },
            role: "analyst",
            account: { id: 7, display_name: "Eric G" },
            account_id: 7,
            profile_type: "analyst",
          }),
        );
      if (path === "/api/reference-portfolios") return Promise.resolve(Response.json(standing));
      if (path.startsWith("/api/issuers/"))
        return Promise.resolve(Response.json({ latest_run: "", runs: 0, latest_as_of: "" }));
      if (path === "/api/submissions") return Promise.resolve(Response.json({ id: "draft" }));
      if (path === "/api/submissions/draft/files?name=annual.txt")
        return Promise.resolve(Response.json({ name: "annual.txt" }));
      if (path === "/api/submissions/draft/reading")
        return Promise.resolve(
          Response.json({
            documents: [{ source: "annual.txt", kind: "annual_report" }],
            ignored: [],
            error: "",
          }),
        );
      if (path === "/api/submissions/draft/summary")
        return Promise.resolve(
          Response.json({
            documents: [{ source: "annual.txt", kind: "annual_report" }],
            ignored: [],
            error: "",
            cap: "30",
            modules: ["CP-0"],
            items: [],
            omitted: [],
            changes: "first run",
            model: "gpt",
            effort: "balanced",
            ...summary,
          }),
        );
      throw new Error(`Unexpected request ${path}`);
    }),
  );
  return calls;
}

it("uses the summary's canonical analyst name after it differs from run access", async () => {
  const calls = signedSummaryPage({ digest: "reviewed", submitted_by: "Ana L" });
  render(<StartRun mode="live" signIn navigate={vi.fn()} />);

  expect(await screen.findByText("Your analyst name: Eric G")).toBeVisible();
  expect(screen.queryByLabelText("Your name")).toBeNull();
  fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), {
    target: { files: [new File(["annual"], "annual.txt", { type: "text/plain" })] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));

  const review = await screen.findByRole("heading", { name: "Review and start" });
  expect(review).toBeVisible();
  expect(screen.getAllByText("Ana L").length).toBeGreaterThan(0);
  expect(screen.queryByText("Eric G")).toBeNull();
  const summaryCall = calls.find((call) => call.path.endsWith("/summary"));
  expect(summaryCall).toBeDefined();
  const body = summaryCall?.init?.body;
  expect(typeof body).toBe("string");
  const sent = JSON.parse(body as string) as {
    context: Record<string, unknown>;
    submitted_by: string;
  };
  expect(sent.submitted_by).toBe("Eric G");
  expect(sent.context).not.toHaveProperty("run_access");
  expect(sent.context).not.toHaveProperty("role");
  expect(sent.context).not.toHaveProperty("account");
  expect(sent.context).not.toHaveProperty("account_id");
  expect(sent.context).not.toHaveProperty("profile_type");
});

async function reviewSignedSummary() {
  render(<StartRun mode="live" signIn navigate={vi.fn()} />);
  await screen.findByText("Your analyst name: Eric G");
  fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), {
    target: { files: [new File(["annual"], "annual.txt", { type: "text/plain" })] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
}

it("tells a signed analyst a summary with no digest could not be approved", async () => {
  signedSummaryPage({ digest: "", submitted_by: undefined });
  await reviewSignedSummary();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This summary could not be approved. Select Review run to request a new summary.",
  );
  expect(screen.queryByText(/authorized analyst name/)).toBeNull();
});

it("still names the analyst error when a digested signed summary lacks a valid name", async () => {
  signedSummaryPage({ digest: "reviewed", submitted_by: 12 });
  await reviewSignedSummary();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The run summary did not include the authorized analyst name.",
  );
});

it.each([
  ["missing", undefined],
  ["malformed", { can_prepare: true, analyst_name: 12 }],
])("fails closed for signed-in context with %s run access", async (_label, runAccess) => {
  const calls = page(runAccess);

  expect(await screen.findByRole("alert")).toHaveTextContent("run options could not be loaded");
  expect(screen.queryByLabelText("Documents")).toBeNull();
  expect(calls).not.toContain("/api/submissions");
  expect(calls).not.toContain("/api/reference-portfolios");
});
