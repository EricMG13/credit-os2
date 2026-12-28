import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { SideBySideCompareView } from "./SideBySideCompareView";
import type { ComparePayload, CompareRequest, QueryRow } from "./workbenchTypes";

const rows = [
  { key: "alpha", name: "Alpha Telecom", creditScore: 1 },
  { key: "beta", name: "Beta Telecom", creditScore: 2 },
  { key: "gamma", name: "Gamma Telecom", creditScore: 3 },
] satisfies [QueryRow, QueryRow, QueryRow];
const revision = "comparison-snapshot";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function compare(onEntityTrace?: (id: string) => void) {
  const requests: CompareRequest[] = [];
  const columns: ComparePayload["columns"] = [
    { ...rows[0], isBenchmark: true, deltaVsBenchmark: {} },
    { ...rows[1], isBenchmark: false, deltaVsBenchmark: { "rec.credit_score": "1" } },
    { ...rows[2], isBenchmark: false, deltaVsBenchmark: { "rec.credit_score": "2" } },
  ];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url !== "/connected/coverage/compare" || typeof init?.body !== "string")
      throw new Error(`Expected a Coverage compare request, received ${url}`);
    const request = JSON.parse(init.body) as CompareRequest;
    requests.push(request);
    return Promise.resolve(
      Response.json({
        schemaVersion: 2,
        snapshotRevision: revision,
        warnings: [],
        data: {
          columns: columns
            .filter(({ key }) => request.ids.includes(key))
            .map((column) =>
              onEntityTrace ? { ...column, traceId: `own-entity-${column.key}` } : column,
            ),
        },
      }),
    );
  });
  render(
    <SideBySideCompareView
      context={{ scope: { kind: "all" } }}
      snapshotRevision={revision}
      cohortRevision={revision}
      getRevision={() => revision}
      rows={rows}
      selectedKeys={new Set(rows.map(({ key }) => key))}
      reloadRevision={() => {
        throw new Error("The pinned snapshot must not be reloaded");
      }}
      onTrace={
        onEntityTrace ??
        (() => {
          throw new Error("An entity chip must not open the trace drawer");
        })
      }
      periodKey={null}
      revisionPending={false}
    />,
  );
  return requests;
}

it("removes each entity immediately and moves focus to the next, previous, then Add entity", async () => {
  const requests = compare();
  await screen.findByRole("table", { name: "Side-by-side comparison" });
  const button = (name: string) => screen.getByRole("button", { name: `Remove ${name}` });
  const alpha = button("Alpha Telecom");
  const beta = button("Beta Telecom");
  const gamma = button("Gamma Telecom");
  const add = screen.getByRole("combobox", { name: "Add entity" });
  const removals = [
    [beta, gamma, "Beta Telecom", 2],
    [gamma, alpha, "Gamma Telecom", 1],
    [alpha, add, "Alpha Telecom", 0],
  ] as const;
  for (const [chip, next, label, count] of removals) {
    chip.focus();
    fireEvent.click(chip);
    expect(screen.getByText(`${String(count)} of 6 selected`)).toBeVisible();
    expect(within(add).getByRole("option", { name: label })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: `Remove ${label}` })).not.toBeInTheDocument();
    await waitFor(() => {
      expect(chip).not.toBeInTheDocument();
      expect(next).toHaveFocus();
    });
  }
  expect(requests.map(({ ids }) => ids)).toEqual([
    ["alpha", "beta", "gamma"],
    ["alpha", "gamma"],
  ]);
});

it("keeps the exact Delta Trace operands behind a closed disclosure button", async () => {
  compare();
  const row = within(await screen.findByRole("row", { name: /^Credit score/u }));
  const cell = within(row.getByRole("cell", { name: /^2.*Δ vs Benchmark/u }));
  const trigger = cell.getByRole("button", { name: "Delta Trace" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  const id = trigger.getAttribute("aria-controls");
  expect(id).toMatch(/\S/u);
  const panel = document.getElementById(id ?? "");
  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(panel).toHaveTextContent("2 − 1 = 1");
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(cell.getByText("2 − 1 = 1", { exact: true })).toBeVisible();
});

it("U14-C03 exposes one labelled trace per entity and retains the field delta proof", async () => {
  const touched = vi.fn();
  compare(touched);
  const table = within(await screen.findByRole("table", { name: "Side-by-side comparison" }));
  expect(table.queryAllByRole("button", { name: /^Trace$/u })).toHaveLength(0);
  for (const [name, key] of [
    ["Alpha Telecom", "alpha"],
    ["Beta Telecom", "beta"],
    ["Gamma Telecom", "gamma"],
  ] as const) {
    const trace = table.getByRole("button", {
      name: new RegExp(`(?:Trace|sources).*${name}|${name}.*(?:Trace|sources)`, "i"),
    });
    fireEvent.click(trace);
    expect(touched).toHaveBeenLastCalledWith(`own-entity-${key}`);
  }
  expect(touched.mock.calls).toEqual([
    ["own-entity-alpha"],
    ["own-entity-beta"],
    ["own-entity-gamma"],
  ]);
  const row = within(table.getByRole("row", { name: /^Credit score/u }));
  const beta = within(row.getByRole("cell", { name: /^2.*Δ vs Benchmark/u }));
  fireEvent.click(beta.getByRole("button", { name: /^Delta Trace$/u }));
  expect(beta.getByText("2 − 1 = 1", { exact: true })).toBeVisible();
});
