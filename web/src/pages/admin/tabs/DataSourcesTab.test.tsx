import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "../../connected/MarketFileSettings";
import { press } from "../../connected/MarketFileSettings.support";
import DataSourcesTab from "./DataSourcesTab";

const queuePath = "/admin/api/data/unmatched";
const approvalPath = "/admin/api/data/batch-approve-figi";
const exact = {
  id: 11,
  raw_name: "Harbour Term Loan",
  candidate_issuer_id: " harbour-holdings ",
  figi: " BBG000BLNNH6 ",
  match_kind: "exact_figi",
};
const candidates = [
  exact,
  { ...exact, id: 17, raw_name: "Harbour Group Ltd", match_kind: "name_candidate" },
  { id: 23, raw_name: "Harbour", candidate_issuer_id: null, figi: null, match_kind: "unmatched" },
  { ...exact, id: 24, raw_name: "Harbour Senior Loan", candidate_issuer_id: " " },
  { ...exact, id: 25, raw_name: "Harbour Senior Notes", figi: " " },
];
const initialUrl = window.location.href;

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", initialUrl);
});

function stubFetch(...responses: Response[]) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(() => {
    const response = responses.shift();
    return response ? Promise.resolve(response) : Promise.reject(new Error("Unexpected fetch"));
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

function loadQueue() {
  press(screen.getByRole("button", { name: "Load data sources" }));
}

function check(name: string) {
  fireEvent.click(screen.getByRole("checkbox", { name }));
}

function enterReason(value: string) {
  fireEvent.change(screen.getByRole("textbox", { name: "Approval reason" }), {
    target: { value },
  });
}

async function review() {
  press(screen.getByRole("button", { name: "Review approvals" }));
  return within(await screen.findByRole("dialog", { name: "Confirm exact FIGI approvals" }));
}

describe("Data and sources", () => {
  it("loads on request and approves only an exact FIGI with a reviewed reason", async () => {
    const fetcher = stubFetch(
      Response.json({ candidates }),
      Response.json({ approved: [11], rejected: {} }),
    );
    render(<DataSourcesTab />);
    expect(screen.getByRole("heading", { name: "Data and sources" })).toBeVisible();
    expect(fetcher).not.toHaveBeenCalled();

    loadQueue();
    expect(await screen.findByRole("rowheader", { name: exact.raw_name })).toBeVisible();
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(queuePath, { cache: "no-store" });
    expect(screen.getAllByRole("rowheader").map((header) => header.textContent)).toEqual(
      candidates.map((row) => row.raw_name),
    );
    const eligible = screen.getByRole("checkbox", {
      name: "Select Harbour Term Loan (candidate 11)",
    });
    expect(eligible).toBeEnabled();
    for (const row of candidates.slice(1)) {
      const manual = screen.getByRole("checkbox", {
        name: `Select ${row.raw_name} (candidate ${String(row.id)})`,
      });
      expect(manual).toBeDisabled();
    }
    expect(screen.getAllByText("Manual review required")).toHaveLength(4);
    expect(screen.getAllByText("–")).toHaveLength(4);
    fireEvent.click(eligible);
    enterReason("   ");
    expect(screen.getByRole("button", { name: "Review approvals" })).toBeDisabled();
    enterReason("  Verified against the instrument record  ");

    const firstReview = await review();
    expect(firstReview.getByText("Pending → Approved for harbour-holdings")).toBeVisible();
    expect(firstReview.getByText("BBG000BLNNH6").textContent).toBe("BBG000BLNNH6");
    expect(firstReview.getByText("Verified against the instrument record")).toBeVisible();
    expect(firstReview.queryByText("Harbour Group Ltd")).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);
    press(firstReview.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(1);

    const confirmation = await review();
    press(confirmation.getByRole("button", { name: "Approve selected matches" }));
    expect(await screen.findByRole("status")).toHaveTextContent("1 approved · 0 declined");
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(fetcher).toHaveBeenNthCalledWith(2, approvalPath, {
      cache: "no-store",
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: '{"candidate_ids":[11],"reason":"Verified against the instrument record"}',
    });
    expect(screen.queryByRole("rowheader", { name: exact.raw_name })).not.toBeInTheDocument();
    expect(screen.getAllByText("Manual review required")).toHaveLength(4);
  });

  it.each([
    [401, "An authenticated Admin session is required."],
    [403, "An authenticated Admin session is required."],
    [404, "The match queue is unavailable on this service."],
    [501, "The match queue is unavailable on this service."],
  ])("shows a queue HTTP %i as an error and offers retry", async (status, message) => {
    const fetcher = stubFetch(
      Response.json({ candidates: [exact] }),
      Response.json({ error: "unavailable" }, { status }),
      Response.json({ candidates: [] }),
    );
    render(<DataSourcesTab />);
    loadQueue();
    await screen.findByRole("rowheader", { name: exact.raw_name });
    press(screen.getByRole("button", { name: "Reload queue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByRole("rowheader")).not.toBeInTheDocument();
    expect(screen.queryByText("No unmatched candidates are pending.")).not.toBeInTheDocument();
    press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No unmatched candidates are pending.")).toBeVisible();
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it.each([
    [200, "Batch approval could not be confirmed", true],
    [401, "An authenticated Admin session is required.", false],
    [403, "An authenticated Admin session is required.", false],
    [404, "Batch approval is unavailable", true],
    [501, "Batch approval is unavailable", true],
  ])("handles an unconfirmed approval (HTTP %i)", async (status, message, retain) => {
    const fetcher = stubFetch(
      Response.json({ candidates: [exact] }),
      Response.json({ approved: [], rejected: {} }, { status }),
    );
    render(<DataSourcesTab />);
    loadQueue();
    await screen.findByRole("rowheader", { name: exact.raw_name });
    check("Select Harbour Term Loan (candidate 11)");
    enterReason("Confirmed issuer");
    const confirmation = await review();
    press(confirmation.getByRole("button", { name: "Approve selected matches" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryAllByRole("rowheader")).toHaveLength(retain ? 1 : 0);
    const retry = retain ? "Reload queue" : "Try again";
    expect(screen.getByRole("button", { name: retry })).toBeEnabled();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("applies partial approvals and keeps the declined candidate with the reason", async () => {
    const second = { ...exact, id: 12, raw_name: "Harbour Notes", figi: "BBG000BPH459" };
    stubFetch(
      Response.json({ candidates: [exact, second] }),
      Response.json({ approved: [11], rejected: { 12: "figi_conflict" } }),
    );
    render(<DataSourcesTab />);
    loadQueue();
    await screen.findByRole("rowheader", { name: exact.raw_name });
    check("Select Harbour Term Loan (candidate 11)");
    check("Select Harbour Notes (candidate 12)");
    enterReason("Confirmed issuer");
    const confirmation = await review();
    press(confirmation.getByRole("button", { name: "Approve selected matches" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("1 approved · 1 declined");
    expect(screen.getByText("FIGI is linked to a different issuer")).toBeVisible();
    expect(screen.queryByRole("rowheader", { name: exact.raw_name })).not.toBeInTheDocument();
    expect(screen.getByRole("rowheader", { name: second.raw_name })).toBeVisible();
  });

  it("loads the existing market settings only after opening their panel", async () => {
    const fetcher = stubFetch(Response.json({ error: "Market unavailable" }, { status: 404 }));
    render(<DataSourcesTab />);
    expect(fetcher).not.toHaveBeenCalled();

    const panel = screen.getByText("Market file and OpenFIGI").closest("details");
    if (!panel) throw new Error("Expected market settings disclosure");
    panel.open = true;
    fireEvent(panel, new Event("toggle"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Market unavailable");
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe("/connected/admin/market");
  });
});

describe("Legacy market file fragment", () => {
  it("offers the redirect only for the exact fragment and preserves its DOM target", async () => {
    stubFetch(Response.json({ error: "Market unavailable" }, { status: 404 }));
    window.history.replaceState(null, "", "/settings#market-file-other");
    render(<MarketFileSettings />);
    expect(document.getElementById("market-file")).toHaveTextContent("Market file");
    expect(screen.queryByRole("link", { name: "Open Data and sources" })).not.toBeInTheDocument();

    act(() => {
      window.history.replaceState(null, "", "/settings#market-file");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(screen.getByRole("link", { name: "Open Data and sources" })).toHaveAttribute(
      "href",
      "/admin/data",
    );
    expect(document.getElementById("market-file")).toBeVisible();
    expect(await screen.findByRole("alert")).toHaveTextContent("Market unavailable");
  });
});
