// WEBAPP-X-REPORTS-Q-025: a Resources rail link records the deliverable to focus on the Overview
// entry, then the browser opens a new Deliverables entry whose state does not carry it.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { Snapshot } from "./publishedReport";

const snapshot = {
  catalogue: {
    real: [
      {
        id: "acme",
        name: "Acme",
        issuer: "Acme",
        title: "",
        date: "",
        period: "FY2026",
        sector: "",
        metrics: {},
      },
    ],
  },
  reportFolder: "acme",
  workspace: {
    runs: {
      acmeKey: {
        folder: "acme",
        issuer: "Acme",
        issuerKey: "acme",
        asOf: "2026-11-16",
        period: "FY2026",
        pathway: "credit_snapshot",
        modules: {},
        publicationVerified: true,
        evidence: {
          sources: [],
          unused: [],
          unrecorded: [],
          handoffs: [],
          downloads: [],
          zip: null,
        },
      },
    },
    outputs: {},
    handoffs: {},
    models: [],
  },
  chips: {},
} as unknown as Snapshot;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("focuses the deliverable tile after a Resources rail link opens Deliverables", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/snapshot?run=acme"
          ? Response.json(snapshot)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", "/report/acme#overview");
  // jsdom does not follow hash links; do what the browser does after the click handlers ran:
  // a new history entry with its own state, then hashchange.
  const follow = (event: MouseEvent) => {
    const link = (event.target as Element).closest("a[href='#deliverables']");
    if (!link) return;
    event.preventDefault();
    window.history.pushState(null, "", "/report/acme#deliverables");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  };
  try {
    render(<ReportReader id="acme" mode="live" />);
    const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
    // Added after the page's own listeners, as the default action runs after them all.
    document.addEventListener("click", follow);
    within(rail)
      .getByRole("link", { name: /Credit Snapshot/ })
      .click();
    await waitFor(() => {
      expect(document.activeElement).toBe(document.querySelector("[data-deliverable-id]"));
    });
    expect(document.activeElement?.getAttribute("data-deliverable-id")).toBe("credit-snapshot");
  } finally {
    document.removeEventListener("click", follow);
  }
});

function stubSnapshot() {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/snapshot?run=acme"
          ? Response.json(snapshot)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
}

function goTo(hash: string) {
  window.history.pushState(null, "", `/report/acme${hash}`);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

const staleState = { reportDeliverableFocusId: "credit-snapshot" };

it("does not focus a tile when a non-link rail click precedes opening Deliverables by the tab", async () => {
  stubSnapshot();
  window.history.replaceState(staleState, "", "/report/acme#overview");
  render(<ReportReader id="acme" mode="live" />);
  const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
  (rail.closest("aside") ?? rail).click();
  goTo("#deliverables");
  await waitFor(() => {
    expect(document.querySelector("[data-deliverable-id]")).not.toBeNull();
  });
  expect(document.activeElement).toBe(document.body);
});

it("drops an armed rail id when navigation does not reach Deliverables", async () => {
  stubSnapshot();
  window.history.replaceState(null, "", "/report/acme#overview");
  render(<ReportReader id="acme" mode="live" />);
  const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
  const link = within(rail).getByRole("link", { name: /Credit Snapshot/ });
  const stop = (event: MouseEvent) => {
    event.preventDefault();
  };
  document.addEventListener("click", stop);
  try {
    link.click();
  } finally {
    document.removeEventListener("click", stop);
  }
  goTo("#modules");
  goTo("#deliverables");
  await waitFor(() => {
    expect(document.querySelector("[data-deliverable-id]")).not.toBeNull();
  });
  expect(document.activeElement).toBe(document.body);
});

it("focuses the tile when a navigating document listener runs before the page's own", async () => {
  stubSnapshot();
  window.history.replaceState(null, "", "/report/acme#overview");
  // Registered before render, so it precedes every listener the page adds: the navigation runs
  // before any page-level document click listener, as when the page's effects have not run yet.
  const follow = (event: MouseEvent) => {
    if (!(event.target as Element).closest("a[href='#deliverables']")) return;
    event.preventDefault();
    window.history.pushState(null, "", "/report/acme#deliverables");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  };
  document.addEventListener("click", follow);
  try {
    render(<ReportReader id="acme" mode="live" />);
    const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
    within(rail)
      .getByRole("link", { name: /Credit Snapshot/ })
      .click();
    await waitFor(() => {
      expect(document.activeElement?.getAttribute("data-deliverable-id")).toBe("credit-snapshot");
    });
  } finally {
    document.removeEventListener("click", follow);
  }
});

it("does not arm the rail id on a modified click that opens the link elsewhere", async () => {
  stubSnapshot();
  window.history.replaceState(null, "", "/report/acme#overview");
  render(<ReportReader id="acme" mode="live" />);
  const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
  const link = within(rail).getByRole("link", { name: /Credit Snapshot/ });
  const stop = (event: MouseEvent) => {
    event.preventDefault();
  };
  document.addEventListener("click", stop);
  try {
    fireEvent.click(link, { ctrlKey: true });
  } finally {
    document.removeEventListener("click", stop);
  }
  goTo("#deliverables");
  await waitFor(() => {
    expect(document.querySelector("[data-deliverable-id]")).not.toBeNull();
  });
  expect(document.activeElement).toBe(document.body);
});

it("drops an armed rail id when the report unmounts before reaching Deliverables", async () => {
  stubSnapshot();
  window.history.replaceState(null, "", "/report/acme#overview");
  render(<ReportReader id="acme" mode="live" />);
  const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
  const stop = (event: MouseEvent) => {
    event.preventDefault();
  };
  document.addEventListener("click", stop);
  try {
    within(rail)
      .getByRole("link", { name: /Credit Snapshot/ })
      .click();
  } finally {
    document.removeEventListener("click", stop);
  }
  cleanup();
  window.history.replaceState(null, "", "/report/acme#deliverables");
  render(<ReportReader id="acme" mode="live" />);
  await waitFor(() => {
    expect(document.querySelector("[data-deliverable-id]")).not.toBeNull();
  });
  expect(document.activeElement).toBe(document.body);
});

it("leaves the Overview entry without a focus id after a modified click", async () => {
  stubSnapshot();
  window.history.replaceState(null, "", "/report/acme#overview");
  render(<ReportReader id="acme" mode="live" />);
  const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
  const stop = (event: MouseEvent) => {
    event.preventDefault();
  };
  document.addEventListener("click", stop);
  try {
    fireEvent.click(within(rail).getByRole("link", { name: /Credit Snapshot/ }), { ctrlKey: true });
  } finally {
    document.removeEventListener("click", stop);
  }
  expect(
    (window.history.state as Record<string, unknown> | null)?.reportDeliverableFocusId,
  ).toBeUndefined();
});
