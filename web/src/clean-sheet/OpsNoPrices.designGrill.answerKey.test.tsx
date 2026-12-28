import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountSettings } from "../pages/connected/AccountSettings";
import { HelpPage } from "../pages/connected/HelpPage";
import { Workspace } from "../pages/connected/Workspace";
import type { StartDraft } from "../pages/run/slice-start";
import { runFixture, show, showFixture } from "../pages/run/test-helpers";
import { AdminConsole } from "./AdminConsole";
import { LandingPage } from "./LandingPage";

const FORBIDDEN_COPY = /USD|Spend(?:s|ing)?|spent|\b(?:caps?|prices?)\b|cost-capped/i;
const STATIC_PRICE = /USD|\p{Sc}\s*\d|\b(?:caps?|spend\w*|spent|costs?|price\w*|paid|budget)\b/iu;

function stubReads(responses: Record<string, unknown>, missing = 404) {
  const fetchRead = vi.fn((input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
    const body = Object.hasOwn(responses, url) ? responses[url] : undefined;
    return Promise.resolve(
      body === undefined ? new Response(null, { status: missing }) : Response.json(body),
    );
  });
  vi.stubGlobal("fetch", fetchRead);
  return fetchRead;
}

afterEach(() => {
  cleanup();
  window.sessionStorage.removeItem("credit-os.admin.reveal-usd");
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AK-DG12 ops, help, account, landing, and static /run/* have zero price or cap UI", () => {
  it("AdminConsole shows Configured pathways without caps even when context has caps", async () => {
    const fetchRead = stubReads({
      "/auth/me": { account: { id: 1, display_name: "Ada", profile_type: "admin" } },
      "/connected/context": {
        run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
        identity: { issuer_name: "", issuer_id: "" },
        copilot_models: { gpt: ["balanced"] },
        submission_caps_usd: {
          lite_credit_assessment: "20",
          credit_snapshot: "30",
          deep_credit_assessment: "50",
          credit_screening: "10",
          custom: "50",
        },
        run_access: { can_prepare: true, analyst_name: "Ada" },
      },
      "/admin/api/spend": {
        settled_usd: "17.50",
        held_usd: "0.45",
        unknown_exposure_usd: "2.70",
        iq_budget_remaining_usd: "20.25",
        signal_budget_remaining_usd: "1.50",
      },
    });
    const { container } = render(<AdminConsole mode="live" readOnly={false} signIn signal />);
    const name = "Configured pathways";
    const region = await screen.findByRole("region", { name });
    expect(within(region).getByRole("heading", { level: 2, name })).toBeVisible();
    const headers = await within(region).findAllByRole("columnheader");
    expect(headers.map((cell) => cell.textContent.trim())).toEqual(["Pathway", "Base modules"]);
    expect(await screen.findByRole("link", { name: "Market file settings" })).toBeVisible();
    expect(
      screen.getByText("Review run access, configured pathways, and model routing."),
    ).toBeVisible();
    expect(
      screen.getByText("Inspect or submit governed analysis runs on configured pathways."),
    ).toBeVisible();
    expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
    fireEvent.click(screen.getByRole("tab", { name: "Controls" }));
    const controls = within(screen.getByRole("tabpanel", { name: "Controls" }));
    const hideUsd = await controls.findByRole("checkbox", { name: "Hide USD" });
    expect(hideUsd).toBeChecked();
    expect(hideUsd).toBeEnabled();
    expect(fetchRead.mock.calls.map(([path]) => path)).not.toContain("/admin/api/spend");

    fireEvent.click(controls.getByRole("button", { name: "Load spend and controls" }));
    expect(await controls.findAllByText("—")).toHaveLength(5);
    expect(controls.getByText("USD chart masked while Hide USD is enabled")).toBeVisible();
    const panel = screen.getByRole("tabpanel", { name: "Controls" });
    expect(panel.innerHTML).not.toMatch(/(?:USD\s+\d|17\.50|0\.45|2\.70|20\.25|1\.50)/u);
    expect(region).not.toHaveTextContent(FORBIDDEN_COPY);
  });

  it.each(["admin", "analyst"] as const)(
    "AccountSettings omits spend and cap wording for %s",
    async (profile) => {
      stubReads(
        {
          "/auth/me": { account: { id: 2, display_name: "Casey", profile_type: profile } },
          "/signal/api/admin/sources/pending-count": { pending: 1 },
        },
        503,
      );
      const { container } = render(<AccountSettings signIn readOnly={false} signal />);
      expect(await screen.findByText(/review the summary before you submit/i)).toBeVisible();
      if (profile === "admin") {
        expect(screen.getByRole("link", { name: "View AI settings" })).toBeVisible();
        expect(screen.getByText("Review Signal’s AI status and feature switches.")).toBeVisible();
        expect(await screen.findByText("1 awaiting review")).toBeVisible();
        await screen.findByRole("alert");
      }
      expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
    },
  );

  it("HelpPage, LandingPage, and Workspace omit all run-price and cap copy", async () => {
    const help = render(<HelpPage signal readOnly={false} />);
    expect(
      within(help.container).getByText(
        /A live run calls the configured model provider\. A no-cost test makes no paid provider calls\./,
      ),
    ).toBeVisible();
    expect(help.container).not.toHaveTextContent(FORBIDDEN_COPY);
    cleanup();
    stubReads({
      "/connected/library": { catalogue: { real: [] } },
      "/connected/activity": {
        updated: "2026-11-28T10:00:00Z",
        held: "",
        ended_total: 0,
        runs: [],
        ended: [],
      },
    });
    const landing = render(<LandingPage readOnly={false} signal />);
    expect(await screen.findByText(/^Activity updated /)).toBeVisible();
    expect(
      within(landing.container).getByText(/prepare governed runs with evidence/i),
    ).toBeVisible();
    expect(landing.container).not.toHaveTextContent(FORBIDDEN_COPY);
    cleanup();
    const workspace = render(<Workspace signal admin />);
    expect(await screen.findByText(/^Activity updated /u)).toBeVisible();
    expect(
      within(workspace.container).getByText(
        "Review configured pathways, models, and governance posture.",
      ),
    ).toBeVisible();
    expect(workspace.container).not.toHaveTextContent(FORBIDDEN_COPY);
  });

  it("static Confirm keeps the issuer currency as the only USD text", () => {
    const { slice } = runFixture() as { slice: { drafts: StartDraft[] } };
    const rows = slice.drafts.find((draft) => draft.step === "confirm")?.groups.at(0)?.rows;
    if (!rows) throw new Error("Missing Confirm fixture rows");
    rows.push({ label: "Spending cap", value: "USD 30.00" });
    show("/run/start/confirm", slice);
    const main = screen.getByRole("main");
    expect(within(main).getByText("Reporting currency").parentElement).toHaveTextContent(/USD$/u);
    expect(main.textContent.replace("USD", "")).not.toMatch(STATIC_PRICE);
    expect(within(main).queryByRole("progressbar")).toBeNull();
  });

  it.each([
    ["running", "5", "13"],
    ["capped", "9", "13"],
  ])("static activity %s keeps only the module progress bar", (id, value, max) => {
    showFixture(`/run/activity/${id}`);
    const main = screen.getByRole("main");
    expect(main).not.toHaveTextContent(STATIC_PRICE);
    const bar = within(main).getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", value);
    expect(bar).toHaveAttribute("aria-valuemax", max);
  });

  it("static Start, its confirmation dialog and Started omit cap bars and run-price copy", () => {
    showFixture("/run/start/start");
    const main = screen.getByRole("main");
    const recap = "Everything is ready. Review the recap below before starting the run.";
    expect(within(main).getByText(recap)).toBeVisible();
    expect(within(main).queryByRole("progressbar")).toBeNull();
    expect(main).not.toHaveTextContent(STATIC_PRICE);
    fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).not.toHaveTextContent(STATIC_PRICE);
    expect(within(dialog).queryByRole("progressbar")).toBeNull();
    cleanup();
    showFixture("/run/start/started");
    expect(
      within(screen.getByRole("status")).getByText(
        "This page shows a saved example, so no run was started.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.getByRole("main")).not.toHaveTextContent(STATIC_PRICE);
  });
});
