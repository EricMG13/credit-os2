import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const entry = (id: string, name: string, sector: string, date: string) => ({
  id,
  name,
  issuer: name,
  title: "Lite credit assessment",
  date,
  sector,
  period: "FY2026",
  metrics: {},
});
const run = (id: string, key: string, at: string) => ({
  folder: id,
  issuerKey: key,
  pathway: "lite_credit_assessment",
  publicationVerified: true,
  assessmentScope: "standard",
  publishedAt: at,
  lead: { module: "CP-2", output: `${id}/CP-2.md`, sha256: "a".repeat(64), line: 1, text: "Ok." },
});
const SHELF = {
  catalogue: {
    real: [
      entry("b-1", "Beta Foods", "Food", "2026-03-31"),
      entry("a-1", "Alpha Steel", "Metals", "2026-03-31"),
      entry("c-1", "Gamma Foods", "Food", "2026-03-31"),
    ],
  },
  workspace: {
    runs: {
      b: run("b-1", "beta", "2026-05-01T00:00:00+00:00"),
      a: run("a-1", "alpha", "2026-04-01T00:00:00+00:00"),
      c: run("c-1", "gamma", "2026-06-01T00:00:00+00:00"),
    },
  },
};

function serve(body: object) {
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path !== "/connected/library") return Promise.reject(new Error(`Unexpected ${path}`));
      return Promise.resolve(Response.json(body));
    }),
  );
}

beforeAll(async () => {
  await import("./LibraryIndex");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const names = () => screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

it("draws the preview notice exactly once however many rows there are", async () => {
  serve({ ...SHELF, preview: { reason: "Retained test case, not a published report." } });
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha Steel" });
  expect(screen.getAllByText("Retained test case, not a published report.")).toHaveLength(1);
  expect(screen.getAllByRole("listitem").length).toBeGreaterThanOrEqual(3);
});

it("sorts by issuer, last updated or next event from the Sort control and keeps it in the address", async () => {
  serve(SHELF);
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha Steel" });
  expect(names()).toEqual(["Alpha Steel", "Beta Foods", "Gamma Foods"]);
  fireEvent.change(screen.getByRole("combobox", { name: "Sort" }), {
    target: { value: "updated" },
  });
  expect(names()).toEqual(["Gamma Foods", "Beta Foods", "Alpha Steel"]);
  expect(window.location.search).toContain("sort=updated");
});

it("groups by sector from the Group control, with the issuers of a sector together", async () => {
  serve(SHELF);
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha Steel" });
  fireEvent.change(screen.getByRole("combobox", { name: "Group" }), {
    target: { value: "sector" },
  });
  const food = screen.getByRole("region", { name: "Food" });
  expect(
    within(food)
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent),
  ).toEqual(["Beta Foods", "Gamma Foods"]);
  expect(screen.getByRole("region", { name: "Metals" })).toBeVisible();
  expect(window.location.search).toContain("group=sector");
});

it("reads sort and group from the address", async () => {
  serve(SHELF);
  window.history.replaceState(null, "", "/?sort=updated&group=pathway");
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha Steel" });
  expect(screen.getByRole("combobox", { name: "Sort" })).toHaveValue("updated");
  expect(screen.getByRole("region", { name: "Lite credit assessment" })).toBeVisible();
  expect(names()).toEqual(["Gamma Foods", "Beta Foods", "Alpha Steel"]);
});

it("draws the news count the reply carries and no count for an issuer it does not", async () => {
  serve({
    ...SHELF,
    news: {
      alpha: { count7d: 2, flag: "filing", latest: null },
      beta: { count7d: 0, flag: null, latest: null },
    },
  });
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha Steel" });
  const row = (name: string) => {
    const found = screen
      .getAllByRole("listitem")
      .find((li) => within(li).queryByRole("heading", { name }));
    if (!found) throw new Error(`no row for ${name}`);
    return within(found);
  };
  expect(row("Alpha Steel").getByText("2")).toBeVisible();
  expect(row("Beta Foods").getByText("0")).toBeVisible();
  expect(row("Gamma Foods").queryByText(/^\d+$/)).toBeNull();
});
