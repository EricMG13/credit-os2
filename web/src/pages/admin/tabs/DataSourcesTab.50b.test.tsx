import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { press } from "../../connected/MarketFileSettings.support";
import { IqChat } from "../../iq/IqChat";
import { parseRequestBody, pendingResponse, urlOf } from "../../iq/iqTestHelpers";
import DataSourcesTab from "./DataSourcesTab";
// [SYNTHETIC-UNIT] UI assertions for EX-50B-01 through EX-50B-05 using mocked HTTP.
const admin = "/admin/api/data/connectors";
const analyst = "/connected/iq/data-sources";
const rights = {
  display: true,
  model_processing: false,
  retention: true,
  quote: false,
  export: true,
  onward_distribution: false,
};
const fields = [
  { fieldId: "yield", label: "Yield", unit: "bp", limitations: "Business days only" },
];
const button = (name: string) => screen.getByRole("button", { name });
afterEach(vi.unstubAllGlobals);

it("previews without writing, handles stale and lost replies, and preserves the FIGI review", async () => {
  const candidate = {
    id: 11,
    raw_name: "Harbour",
    candidate_issuer_id: "harbour",
    figi: "BBG000BLNNH6",
    match_kind: "exact_figi",
  };
  const connector = {
    connector_id: "desk",
    display_name: "Desk rates",
    status: "approved",
    last_success_at: null,
    fields: JSON.stringify(fields),
    rights_json: rights,
    supported_dimensions_json: ["period"],
    audience_json: '{"scope":"all_analysts"}',
  };
  const preview = {
    connectorId: "desk",
    currentRev: 1,
    currentStatus: "approved",
    proposedAction: "apply_repair",
    affectedDraftCount: 1,
    affectedEditionCount: 2,
    cacheInvalidationCount: 1,
    affectedItems: [],
    permissionDelta: { quote: { before: true, after: false } },
  };
  const stale = "This source has changed. Review the latest impact.";
  const current = { ...preview, currentRev: 2, currentStatus: "suspended" };
  const receipt = { connectorId: "desk", status: "approved", rev: 3, replayed: true };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ candidates: [candidate] }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(
      Response.json({ error: "stale_preview", message: stale }, { status: 409 }),
    )
    .mockResolvedValueOnce(Response.json(current))
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce(Response.json(receipt))
    .mockResolvedValueOnce(Response.json({ connectors: [{ ...connector, status: "suspended" }] }))
    .mockResolvedValueOnce(Response.json(current))
    .mockResolvedValueOnce(Response.json(current))
    .mockResolvedValueOnce(Response.json({ ...current, currentRev: 4 }))
    .mockResolvedValueOnce(Response.json({ ...receipt, rev: 5, replayed: false }))
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 503 }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  const health = within(screen.getByRole("region", { name: "Connector health" }));
  expect(health.queryByRole("status")).toBeNull();
  press(button("Load data sources"));
  const checkbox = await screen.findByRole("checkbox", { name: /Select Harbour/ });
  const figiReason = screen.getByRole("textbox", { name: "Approval reason" });
  fireEvent.click(checkbox);
  fireEvent.change(figiReason, { target: { value: "Verified issuer" } });
  press(button("Refresh connectors"));
  const trigger = await screen.findByRole("button", { name: "Preview impact" });
  const feedback = health.getByRole("status");
  expect(feedback).toBeEmptyDOMElement();
  const open = () => {
    press(trigger);
    return screen.findByRole("dialog", { name: "Review impact for Desk rates" });
  };
  const send = (reason = "Restore feed") => {
    fireEvent.change(screen.getByRole("textbox", { name: /^Reason/ }), {
      target: { value: reason },
    });
    press(button("Apply"));
  };
  expect(await open()).toHaveTextContent("quote true → false");
  expect(fetcher.mock.calls[2]?.[0]).toBe(`${admin}/desk/impact-preview?action=apply_repair`);
  expect(fetcher.mock.calls[2]?.[1]?.method ?? "GET").toBe("GET");
  expect(fetcher).toHaveBeenCalledTimes(3);
  send();
  expect(await screen.findByRole("alert")).toHaveTextContent(stale);
  expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
  await open();
  send();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    /connector change could not be confirmed/i,
  );
  press(button("Apply"));
  expect(await health.findByText("Desk rates repaired.")).toBe(feedback);
  expect(health.getByRole("status")).toBe(feedback);
  expect(await health.findByText(/^Status suspended/)).toBeVisible();
  expect(fetcher.mock.calls[7]?.[0]).toBe(admin);
  const body = (index: number) => fetcher.mock.calls[index]?.[1]?.body;
  expect(body(6)).toBe(body(5));
  expect(body(6)).toContain('"expectedRev":2');
  const operationId = (index: number) =>
    (parseRequestBody(fetcher.mock.calls[index]?.[1]) as { operationId: string }).operationId;
  expect(operationId(6)).toBeTruthy();
  expect(operationId(6)).not.toBe(operationId(3));
  const focused = () =>
    waitFor(() => {
      expect(trigger).toHaveFocus();
    });
  await focused();
  fireEvent.keyDown(await open(), { key: "Escape" });
  await focused();
  press(within(await open()).getByRole("button", { name: "Cancel" }));
  await focused();
  await open();
  send("Restore suspended feed");
  expect(await health.findByRole("alert")).toHaveTextContent(
    /connector health could not be confirmed/i,
  );
  expect(feedback).toHaveTextContent("Desk rates repaired.");
  expect(health.queryByText(/^Status /)).toBeNull();
  expect(screen.queryByText("No unmatched candidates are pending.")).toBeNull();
  expect(checkbox).toBeChecked();
  expect(figiReason).toHaveValue("Verified issuer");
});

it("loads permitted metadata only when the mounted IQ picker is opened", async () => {
  const source = {
    connectorId: "desk",
    displayName: "Desk rates",
    sourceClass: "macro",
    cutoffPolicy: "as_of_date",
    freshness: "fresh",
    coverage: ["period"],
    fields,
    rights,
    credentialBindingName: "SECRET_VALUE",
  };
  const fetcher = vi.fn<typeof fetch>((input) =>
    urlOf(input) === analyst
      ? Promise.resolve(Response.json({ connectors: [source] }))
      : pendingResponse(),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<IqChat search="?source=desk" />);
  expect(fetcher.mock.calls.some(([input]) => urlOf(input).startsWith(analyst))).toBe(false);
  press(button("Data sources"));
  const picker = within(await screen.findByRole("region", { name: "Data sources" }));
  expect(await picker.findByText("Desk rates")).toBeVisible();
  const details = ["as of date", "period", /Yield/, /· bp/, "Business days only", /macro · fresh/];
  for (const text of details) {
    expect(picker.getByText(text)).toBeVisible();
  }
  expect(picker.getAllByText(/ · (Allowed|Denied)$/)).toHaveLength(6);
  expect(picker.queryByText("SECRET_VALUE")).toBeNull();
});

it.each([
  [{ displayText: "4.3x", valueText: "4.3", unit: "x", scale: "", currency: null }, "4.3x"],
  [
    { displayText: "", valueText: "42", unit: "per year", scale: "million", currency: "USD" },
    "USD 42 million per year",
  ],
  [{ valueText: "0", unit: "bp", scale: "", currency: null }, "0 bp"],
] as const)("formats a permitted observation (%o)", async (amount, expected) => {
  const observation = {
    connectorId: "desk",
    observationId: "one",
    period: "2026-11",
    status: "fresh",
    definition: "Desk observation",
    limitations: "",
    rights,
    ...amount,
  };
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(Response.json({ observation })));
  render(<IqChat search="?source=desk&obs=one" />);
  expect(await screen.findByText(expected)).toBeVisible();
});

it("shows the same unavailable card for restricted and unknown mounted IQ links", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 403 }))
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 404 }));
  vi.stubGlobal("fetch", fetcher);
  const { container, rerender } = render(<IqChat search="?source=restricted&obs=one" />);
  await screen.findByRole("heading", { name: "Unavailable" });
  expect(screen.getByText("This item is unavailable.")).toBeVisible();
  const refused = container.textContent;
  rerender(<IqChat search="?source=missing&obs=two" />);
  await screen.findByRole("heading", { name: "Unavailable" });
  expect(container.textContent).toBe(refused);
  expect(fetcher.mock.calls.map(([input]) => input)).toEqual([
    `${analyst}/restricted/observations/one`,
    `${analyst}/missing/observations/two`,
  ]);
});

it("renders Data sources without chat fetches when iqChatAccess is false", async () => {
  const fetcher = vi.fn<typeof fetch>((input) =>
    urlOf(input) === analyst
      ? Promise.resolve(Response.json({ connectors: [source] }))
      : Promise.reject(new Error(`unexpected fetch ${urlOf(input)}`)),
  );
  vi.stubGlobal("fetch", fetcher);
  render(
    <IqChat
      search=""
      flags={{
        workspacePreview: false,
        previewSendEnabled: false,
        selectionWritesEnabled: false,
        iqChatAccess: false,
        activeModel: {
          id: "copilot-luna-xhigh",
          label: "Luna · Extra high",
          vendor: "OpenAI",
          family: "GPT-6 Luna",
          route: "via Copilot",
          thinking: "Extra high",
        },
        catalogAlternatives: [],
      }}
    />,
  );
  expect(fetcher).not.toHaveBeenCalled();
  expect(screen.queryByText("Could not load chats.")).toBeNull();
  press(button("Data sources"));
  const picker = within(await screen.findByRole("region", { name: "Data sources" }));
  expect(await picker.findByText("Desk rates")).toBeVisible();
  expect(fetcher.mock.calls.map(([input]) => urlOf(input))).toEqual([analyst]);
});
