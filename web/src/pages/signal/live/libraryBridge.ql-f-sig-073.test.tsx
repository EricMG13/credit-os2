// D-SIG-056 (T-SIG-073-E02). The library index below has the shape `_library_index` and
// `_report_metadata` write (react_frontend/__init__.py:132-181): a published run whose designated
// outputs did not all resolve carries publicationVerified false, assessmentScope "unverified" and
// publishedAt null, and the reply's preview is null. Issuer and figures are synthetic.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { content, format2With, serve, showLive } from "./test-helpers";

const LIBRARY = {
  catalogue: {
    real: [
      {
        id: "tessaly-2026",
        name: "Tessaly Telecom",
        issuer: "Tessaly Telecom",
        title: "Full credit assessment",
        date: "2026-11-15",
        metrics: { net_leverage: { value: "3.4", unit: "x" } },
      },
    ],
  },
  workspace: {
    runs: {
      "run-tessaly": {
        folder: "tessaly-2026",
        issuerKey: "tessaly-telecom",
        pathway: "credit_snapshot",
        publicationVerified: false,
        assessmentScope: "unverified",
        publishedAt: null,
        lead: null,
      },
    },
  },
  preview: null,
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
  window.location.hash = "";
});

describe("run state", () => {
  it("unverified", async () => {
    const service = serve(format2With());
    service.replies.set("GET /connected/library", () => Response.json(LIBRARY));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ linked: [{ name: "Tessaly Telecom", libraryKey: "tessaly-telecom" }] }),
    );
    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    const cards = await content().findAllByLabelText("Credit OS Library report: Tessaly Telecom");
    const card = cards[0] as HTMLElement;
    fireEvent.click(within(card).getByText("Report details"));
    expect(card.textContent).toContain("3.4x");
    expect(card.textContent).not.toContain("Delivered");
  });

  it("draws Unverified, not Delivered, when assessmentScope is unverified even if publicationVerified is true", async () => {
    const service = serve(format2With());
    const unverifiedScopeLibrary = {
      ...LIBRARY,
      workspace: {
        runs: {
          "run-tessaly": {
            ...LIBRARY.workspace.runs["run-tessaly"],
            publicationVerified: true,
            assessmentScope: "unverified",
          },
        },
      },
    };
    service.replies.set("GET /connected/library", () => Response.json(unverifiedScopeLibrary));
    service.replies.set("GET /connected/signal-linked", () =>
      Response.json({ linked: [{ name: "Tessaly Telecom", libraryKey: "tessaly-telecom" }] }),
    );
    showLive("#/signal/main/feed/latest");
    await screen.findByRole("heading", { level: 1, name: "Latest" });
    const cards = await content().findAllByLabelText("Credit OS Library report: Tessaly Telecom");
    const card = cards[0] as HTMLElement;
    fireEvent.click(within(card).getByText("Report details"));
    expect(within(card).getByText("Unverified")).toBeInTheDocument();
    expect(within(card).queryByText("Delivered")).toBeNull();
  });
});
