import { act, cleanup, render, screen, within } from "@testing-library/react";
import { type IProjectionNode, visualElementStore } from "motion/react";
import { SPRING } from "@/motion/tokens";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const run = {
  folder: "acme",
  issuer: "Acme",
  asOf: "2026-11-16",
  period: "FY2026",
  pathway: "credit_snapshot",
  modules: {},
  evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [], zip: null },
} as unknown as PublishedRun;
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
  workspace: { runs: { acmeKey: run }, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

function goTo(hash: string) {
  act(() => {
    window.history.replaceState(null, "", hash);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

function markerId(nav: HTMLElement, link: HTMLElement) {
  const markers = nav.querySelectorAll<HTMLElement | SVGElement>("[data-motion]");
  expect(markers, "one Motion underline in the current report link").toHaveLength(1);
  const marker = markers.item(0);
  expect(link).toContainElement(marker);
  expect(marker).toHaveAttribute("aria-hidden", "true");
  expect(marker.tabIndex).toBe(-1);
  expect(nav.querySelectorAll('[aria-current="page"]')).toHaveLength(1);
  const visual = visualElementStore.get(marker);
  const id = (visual?.projection as IProjectionNode | undefined)?.options.layoutId;
  expect(id).toMatch(/./u);
  const transition = visual?.getProps().transition as Record<string, unknown> | undefined;
  expect(transition?.layout ?? transition?.default ?? transition).toMatchObject(SPRING);
  return id;
}

// D639/D643 replace the CSS anchor underline. History still has no current section.
it("preserves the report section links and moves one marker to the current section", async () => {
  goTo("#history");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  const nav = await screen.findByRole("navigation", { name: "Report sections" });
  const names = "Overview,Changes,News,Modules,Forecast,Evidence,Deliverables,Calendar".split(",");
  const links = names.map((name) => within(nav).getByRole("link", { name }));
  expect(within(nav).getAllByRole("link")).toEqual(links);
  expect(links.map((link) => link.getAttribute("href"))).toEqual(
    names.map((name) => "#" + name.toLowerCase()),
  );
  expect(links.every((link) => link.tabIndex === 0)).toBe(true);
  expect(nav.querySelector('[aria-current="page"]')).toBeNull();
  expect(nav.querySelector("[data-motion]")).toBeNull();

  goTo("#modules");
  const modules = within(nav).getByRole("link", { name: "Modules", current: "page" });
  const id = markerId(nav, modules);
  goTo("#evidence");
  const evidence = within(nav).getByRole("link", { name: "Evidence", current: "page" });
  expect(markerId(nav, evidence)).toBe(id);
  goTo("#history");
  expect(nav.querySelector('[aria-current="page"]')).toBeNull();
  expect(nav.querySelector("[data-motion]")).toBeNull();
});
