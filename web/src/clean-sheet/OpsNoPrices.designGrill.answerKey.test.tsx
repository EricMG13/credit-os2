import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountSettings } from "../pages/connected/AccountSettings";
import { HelpPage } from "../pages/connected/HelpPage";
import { Workspace } from "../pages/connected/Workspace";
import { showFixture } from "../pages/run/test-helpers";
import { AdminConsole } from "./AdminConsole";
import { LandingPage } from "./LandingPage";

const FORBIDDEN_COPY = new RegExp(
  [
    "USD",
    "Spending cap",
    "Pathway USD caps",
    "pathway caps",
    "View AI spend",
    "cost-capped",
    "up to the reviewed cap",
    "monthly AI cap",
    "per-run spending cap",
    "spends money",
    "spends nothing",
    "nothing was spent",
  ].join("|"),
  "i",
);

afterEach(() => {
  cleanup();
  window.location.hash = "";
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AK-DG12 ops, help, account, landing, and static /run/* have zero price or cap UI", () => {
  it("AdminConsole shows Configured pathways without caps even when context has caps", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (url === "/auth/me") {
          return Promise.resolve(
            Response.json({ account: { id: 1, display_name: "Ada", profile_type: "admin" } }),
          );
        }
        if (url === "/connected/context") {
          return Promise.resolve(
            Response.json({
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
            }),
          );
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );

    const { container } = render(<AdminConsole mode="live" readOnly={false} signIn signal />);
    const region = await screen.findByRole("region", { name: "Configured pathways" });
    expect(
      within(region).getByRole("heading", { level: 2, name: "Configured pathways" }),
    ).toBeVisible();
    const headerCells = await within(region).findAllByRole("columnheader");
    const headers = headerCells.map((cell) => cell.textContent.trim());
    expect(headers).toEqual(["Pathway", "Base modules"]);
    expect(await screen.findByRole("link", { name: "RV book settings" })).toBeVisible();
    expect(
      screen.getByText("Review run access, configured pathways, and model routing."),
    ).toBeVisible();
    expect(
      screen.getByText("Inspect or submit governed analysis runs on configured pathways."),
    ).toBeVisible();
    expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
  });

  it.each(["admin", "analyst"] as const)(
    "AccountSettings omits spend and cap wording for %s",
    async (profile) => {
      vi.stubGlobal(
        "fetch",
        vi.fn((input: RequestInfo | URL) => {
          const url =
            typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
          if (url === "/auth/me") {
            return Promise.resolve(
              Response.json({ account: { id: 2, display_name: "Casey", profile_type: profile } }),
            );
          }
          if (url === "/signal/api/admin/sources/pending-count") {
            return Promise.resolve(Response.json({ pending: 1 }));
          }
          return Promise.resolve(new Response(null, { status: 503 }));
        }),
      );

      const { container } = render(
        <AccountSettings signIn readOnly={false} signal profileRevision={0} />,
      );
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

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (url === "/connected/library") {
          return Promise.resolve(Response.json({ catalogue: { real: [] } }));
        }
        if (url === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-11-28T10:00:00Z",
              held: "",
              ended_total: 0,
              runs: [],
              ended: [],
            }),
          );
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    const landing = render(<LandingPage readOnly={false} signal />);
    expect(await screen.findByText(/^Activity updated /)).toBeVisible();
    expect(
      within(landing.container).getByText(/prepare governed runs with evidence/i),
    ).toBeVisible();
    expect(landing.container).not.toHaveTextContent(FORBIDDEN_COPY);
    cleanup();

    const workspace = render(<Workspace signal admin />);
    expect(await screen.findByText(/^Updated /)).toBeVisible();
    expect(
      within(workspace.container).getByText(
        "Review configured pathways, models, and governance posture.",
      ),
    ).toBeVisible();
    expect(workspace.container).not.toHaveTextContent(FORBIDDEN_COPY);
  });

  it("static /run/start/start and /run/start/started omit cap bars and run-price copy", () => {
    showFixture("/run/start/start");
    const startCard = screen.getByRole("heading", { level: 2, name: "Start" }).closest(".shadow-1");
    if (!(startCard instanceof HTMLElement)) throw new Error("missing start card");
    const readiness = screen.getByRole("complementary", { name: "Readiness" });
    expect(
      within(startCard).getByText(
        "Everything is ready. Review the recap below before starting the run.",
      ),
    ).toBeVisible();
    expect(within(readiness).queryByRole("progressbar")).toBeNull();
    expect(startCard).not.toHaveTextContent(FORBIDDEN_COPY);
    expect(readiness).not.toHaveTextContent(FORBIDDEN_COPY);
    cleanup();

    showFixture("/run/start/started");
    const status = screen.getByRole("status");
    const startedReadiness = screen.getByRole("complementary", { name: "Readiness" });
    expect(
      within(status).getByText("This page shows a saved example, so no run was started."),
    ).toBeVisible();
    expect(within(status).queryByRole("progressbar")).toBeNull();
    expect(within(startedReadiness).queryByRole("progressbar")).toBeNull();
    expect(status).not.toHaveTextContent(FORBIDDEN_COPY);
    expect(startedReadiness).not.toHaveTextContent(FORBIDDEN_COPY);
  });
});
