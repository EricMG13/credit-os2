import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { SignalLive } from "./live/SignalLive";
import { format2With, serve } from "./live/test-helpers";

const Q_CROSS =
  "Cross-pathway comparison: Lite credit assessment (2026-03-31) vs Credit snapshot (2026-06-30)";
const Q_OVF = "3 older eligible runs are outside the 25-run comparison window";
const pathToChanges = "/connected/signal/run-changes";
const corvane = "Corvane Packaging";
const hal = "Halvorsen Marine";
const payload = {
  portfolios: [
    { key: "clo", name: "CLO", portfolioScope: "standing", runFolder: null, asOf: "2026-12-06" },
  ],
  covenantQuickFilters: [
    { id: "tight_headroom" as const, label: "Tight headroom", issuerKeys: ["halvorsen"] },
  ],
  runChanges: [corvane, hal].map((issuerName, index) => ({
    runFolder: `run-${String(index)}`,
    issuerKey: index === 0 ? "corvane" : "halvorsen",
    issuerName,
    runAsOf: "2026-06-30",
    pathwayLabel: "Credit snapshot",
    bottomLine: "Margin narrowed.",
    qualifiers: index === 0 ? [Q_CROSS, Q_OVF] : [],
    reportHref: `/report/run-${String(index)}`,
  })),
};
function service() {
  const svc = serve(
    format2With(({ feed }) => {
      feed.views["for-you"] = { top: ["1", "5"], latest: ["5", "1"], older: [], waiting: null };
    }),
  );
  svc.replies.set(`GET ${pathToChanges}`, () => Response.json(payload));
  svc.replies.set("GET /connected/signal-linked", () =>
    Response.json({
      linked: [
        { name: corvane, libraryKey: "corvane" },
        { name: hal, libraryKey: "halvorsen" },
      ],
    }),
  );
  return svc;
}

describe("Signal companions & master-detail split", () => {
  it("keeps split-pane scroll and draws the exact published qualifiers", async () => {
    service();
    render(<SignalLive />);
    fireEvent.click(await screen.findByRole("button", { name: "Split pane" }));
    const list = screen.getByLabelText("Updates list");
    Object.defineProperty(list, "scrollTop", { value: 180, writable: true, configurable: true });
    fireEvent.click(screen.getByRole("button", { name: "Show article previews" }));
    expect(within(list).getByText(/^Corvane will shut two/)).toBeInTheDocument();
    for (const span of list.querySelectorAll(".truncate, .line-clamp-2"))
      expect(span).toHaveAttribute("title", span.textContent);
    const pane = within(screen.getByRole("complementary", { name: "Reading pane" }));
    expect(pane.getByRole("link", { name: "Corvane Packaging" })).toHaveAttribute(
      "href",
      "#/signal/main/issuer/2",
    );
    fireEvent.click(pane.getByRole("button", { name: "More updates on this issuer" }));
    expect(screen.getByPlaceholderText("Search stories")).toHaveValue("Corvane Packaging");
    expect(list.scrollTop).toBe(180);
    fireEvent.click(screen.getByRole("button", { name: "Split pane" }));
    expect(screen.queryByRole("complementary", { name: "Reading pane" })).toBeNull();
    const rail = within(screen.getByRole("complementary", { name: "Recent run changes" }));
    expect(await rail.findByText(Q_CROSS)).toBeInTheDocument();
    expect(rail.getByText(Q_OVF)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\bCP-[A-Z0-9]+\b/);
    fireEvent.click(rail.getByRole("button", { name: /Tight headroom/ }));
    expect(rail.queryByRole("link", { name: "Corvane Packaging" })).not.toBeInTheDocument();
  });

  it("intersects authorized scopes with covenant filters", { timeout: 10_000 }, async () => {
    const svc = service();
    const stories = () =>
      within(screen.getByRole("region", { name: "Feed results" })).getAllByRole("article");
    svc.replies.set("GET /connected/watchlists", () =>
      Response.json({
        watchlists: [{ id: "w1", name: "Focus", kind: "instruments", items: ["SYN01SXS88NT"] }],
      }),
    );
    svc.replies.set(`GET ${pathToChanges}?watchlistId=w1`, () =>
      Response.json({ ...payload, scopeIssuerKeys: ["corvane"], runChanges: [] }),
    );
    svc.replies.set(`GET ${pathToChanges}?portfolioScope=standing&portfolioKey=clo`, () =>
      Response.json({
        ...payload,
        scopeIssuerKeys: ["halvorsen"],
        runChanges: payload.runChanges.slice(1),
      }),
    );
    render(<SignalLive />);
    async function choose(name: string) {
      fireEvent.click(await screen.findByRole("button", { name: /Scope/ }));
      fireEvent.click(await screen.findByRole("option", { name }));
    }
    await choose("Watchlist · Focus");
    await screen.findByText("No published run changes in this scope.");
    expect(stories().every((story) => story.textContent.includes(corvane))).toBe(true);
    await choose("Standing · CLO · 2026-12-06");
    await waitFor(() => {
      expect(stories().every((story) => story.textContent.includes(hal))).toBe(true);
    });
    fireEvent.click(screen.getByRole("button", { name: "Tight headroom" }));
    await choose("Watchlist · Focus");
    await screen.findByText("No published run changes in this scope.");
    expect(screen.getByText("No stories in this scope")).toBeInTheDocument();
  });

  it("U21-02 shows an active covenant filter in the feed with its own Clear, apart from the run-changes rail", async () => {
    service();
    render(<SignalLive />);
    const rail = await screen.findByRole("complementary", { name: "Recent run changes" });
    fireEvent.click(await within(rail).findByRole("button", { name: "Tight headroom" }));
    const outside = () =>
      screen
        .getAllByRole("button", { name: /^Clear .*Tight headroom/i })
        .filter((button) => !rail.contains(button));
    expect(outside()).toHaveLength(1);
    fireEvent.click(outside()[0] as HTMLElement);
    expect(
      within(rail).getByRole("button", { name: "Tight headroom", pressed: false }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Clear .*Tight headroom/i })).toBeNull();
  });

  it.each([true, false])("hides unavailable watchlists (readOnly=%s)", async (readOnly) => {
    const svc = service();
    svc.replies.set("GET /connected/watchlists", () => new Response(null, { status: 404 }));
    render(<SignalLive readOnly={readOnly} />);
    fireEvent.click(await screen.findByRole("button", { name: /Scope/ }));
    expect(within(await screen.findByRole("listbox")).getAllByRole("option")).toHaveLength(2);
    expect(svc.calls.includes("GET /connected/watchlists")).toBe(!readOnly);
  });
});
