import { readFileSync } from "node:fs";
import path from "node:path";
import { useState } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as IqApi from "../connected/iq/api";
import { AnalystViewRow } from "../connected/report/overview/AnalystViewRow";
import { DraftsList } from "./DraftsList";
import { AnalystsSection } from "./IqAdminPanels";
import type { MemoryRow } from "./iq1bApi";
import {
  TEST_SID,
  installIqTestCleanup,
  jsonReply,
  makeDeferred,
  mockFetch,
  parseRequestBody,
  urlOf,
} from "./iqTestHelpers";
import { Memory } from "./Memory";
import { McpServers } from "./McpServers";
import { QueryNotices } from "./QueryNotices";

vi.mock("../connected/iq/api", async (original) => ({
  ...(await original<typeof IqApi>()),
  useIqInputs: () => true,
}));

installIqTestCleanup();

function makeMemoryRow(id: number, text: string, rev: number): MemoryRow {
  return {
    id,
    label: "public",
    text,
    state: "active",
    rev,
    writtenInSession: TEST_SID,
    createdAt: "2026-12-20T09:00:00Z",
    changedAt: "2026-12-20T09:00:00Z",
  };
}

const ANALYST_ROWS = [
  {
    account: { id: 7, name: "Ada Lovelace" },
    percent: 45,
    state: "OK",
    cause: null,
    model: "copilot-luna-xhigh",
  },
];

function AnalystsHarness({
  onSave,
  lockWhileBusy = true,
}: {
  onSave: (id: number, limit: string, model: string) => Promise<boolean>;
  lockWhileBusy?: boolean;
}) {
  const [busyId, setBusyId] = useState<number | null>(null);
  return (
    <AnalystsSection
      rows={ANALYST_ROWS}
      highestRatio="1.10"
      unattributed={0}
      isBusy={(id) => lockWhileBusy && busyId === id}
      onSave={async (id, limit, model) => {
        setBusyId(id);
        try {
          return await onSave(id, limit, model);
        } finally {
          setBusyId(null);
        }
      }}
    />
  );
}

describe("CR-6 IQ views hardening", () => {
  it.each([
    [403, "forbidden"],
    [409, "iq_unavailable"],
    [500, "request_failed"],
    [0, "network"],
  ])("shows optional card load errors for %i %s", async (status, error) => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    mockFetch(() =>
      status ? jsonReply({ error }, status) : Promise.reject(new TypeError("offline")),
    );
    render(
      <>
        <QueryNotices sessionId={TEST_SID} />
        <DraftsList sessionId={TEST_SID} />
        <McpServers />
      </>,
    );
    await waitFor(() => {
      expect(screen.getAllByRole("alert").map((element) => element.textContent)).toEqual([
        "Could not load outbound queries.",
        "Could not load drafts.",
        "Could not load MCP servers.",
      ]);
    });
  });

  it("CR6-01: uses draft.rev, disables edit inputs, and locks while reloading", async () => {
    let gets = 0;
    const patchDeferred = makeDeferred();
    const reloadDeferred = makeDeferred();
    const patchBodies: unknown[] = [];

    mockFetch((input, init) => {
      const [url, method] = [urlOf(input), init?.method ?? "GET"];
      if (url === "/connected/iq/memory" && method === "GET") {
        gets += 1;
        if (gets === 1) {
          return jsonReply({
            rows: [makeMemoryRow(11, "Initial fact", 1)],
            privatePartExists: false,
          });
        }
        if (gets === 2) {
          return jsonReply({
            rows: [makeMemoryRow(11, "Fresh server text", 2)],
            privatePartExists: true,
          });
        }
        return reloadDeferred.promise;
      }
      if (url === "/connected/iq/memory/11" && method === "PATCH") {
        const body = parseRequestBody(init) as { rev: number; text: string };
        patchBodies.push(body);
        if (body.rev === 1) return patchDeferred.promise;
        return jsonReply(makeMemoryRow(11, body.text, 3));
      }
      return jsonReply({ error: "not_found", message: "Not found." }, 404);
    });

    const { rerender } = render(<Memory />);
    expect(await screen.findByText("Initial fact")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "My stale edit" } });
    rerender(<Memory readOnly />);
    rerender(<Memory />);
    expect(await screen.findByText(/Private memory exists/)).toBeVisible();
    expect(screen.getByRole("textbox")).toHaveValue("My stale edit");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByRole("textbox")).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Mark as private" })).toBeDisabled();

    patchDeferred.resolve(
      Response.json(
        {
          error: "revision_conflict",
          message: "Changed.",
          current: { id: 11, rev: 2, state: "active" },
        },
        { status: 409 },
      ),
    );

    const conflictNotice = await screen.findByRole("status", { name: "Revision conflict notice" });
    expect(conflictNotice).toHaveTextContent(/changed elsewhere/i);
    expect(gets).toBe(3);
    expect(screen.getByRole("button", { name: "Edit" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove" })).toBeDisabled();

    reloadDeferred.resolve(
      Response.json({
        rows: [makeMemoryRow(11, "Reloaded server text", 2)],
        privatePartExists: false,
      }),
    );

    expect(await screen.findByText("Reloaded server text")).toBeVisible();
    await waitFor(() => {
      expect(screen.queryByText(/Private memory exists/)).toBeNull();
      expect(screen.getByRole("button", { name: "Edit" })).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Updated after reload" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Updated after reload", { selector: "p" })).toBeVisible();
    expect(patchBodies).toEqual([
      { rev: 1, text: "My stale edit" },
      { rev: 2, text: "Updated after reload" },
    ]);
  });

  it("CR6-07: completing Reviewed does not close an open Add note dialog", async () => {
    const reviewDeferred = makeDeferred();
    let reads = 0;
    let reviewedList: IqApi.InputsReply["reviewed"] = [];

    mockFetch((input, init) => {
      const [url, method] = [urlOf(input), init?.method ?? "GET"];
      if (url === "/auth/me") {
        return jsonReply({ account: { id: 1, display_name: "Z", profile_type: "analyst" } });
      }
      if (url === "/connected/iq/inputs?run=P2" && method === "GET") {
        reads += 1;
        return jsonReply({
          run: { folder: "P2", asOf: "2025-09-30", latest: true },
          canWrite: true,
          canNote: true,
          notes: [],
          withdrawn: [],
          reviewed: reviewedList,
        } satisfies IqApi.InputsReply);
      }
      if (url === "/connected/iq/inputs" && method === "POST") {
        return reviewDeferred.promise;
      }
      return jsonReply({ error: "not_found" }, 404);
    });

    render(<AnalystViewRow folder="P2" />);
    const reviewedButton = await screen.findByRole("button", { name: "Reviewed" });
    fireEvent.click(reviewedButton);
    expect(reviewedButton).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    const dialog = await screen.findByRole("dialog");
    const noteBox = within(dialog).getByRole("textbox", { name: /^Note\*?$/ });
    fireEvent.change(noteBox, { target: { value: "Unsaved management note" } });

    const reviewedEntry = {
      id: 3,
      rev: 1,
      author: { name: "Analyst A", initials: "AA" },
      committedAt: "2026-12-17T09:00:00Z",
      mine: true,
    };
    reviewedList = [reviewedEntry];
    reviewDeferred.resolve(Response.json(reviewedEntry, { status: 201 }));

    await waitFor(() => {
      expect(reads).toBe(2);
      expect(reviewedButton).toBeEnabled();
      expect(reviewedButton).toHaveAttribute("aria-pressed", "true");
    });
    expect(screen.getByRole("button", { name: "Reviewed", hidden: true })).toBe(reviewedButton);

    const openDialog = screen.getByRole("dialog");
    expect(openDialog).toBeInTheDocument();
    expect(within(openDialog).getByRole("textbox", { name: /^Note\*?$/ })).toHaveValue(
      "Unsaved management note",
    );
  });

  it("CR6-08: disables analyst model and budget fields while Save is in flight", async () => {
    let resolveSave!: (ok: boolean) => void;
    const saveDeferred = new Promise<boolean>((resolve) => {
      resolveSave = resolve;
    });
    const onSave = vi.fn(() => saveDeferred);

    render(<AnalystsHarness onSave={onSave} />);
    const modelSelect = screen.getByLabelText("Model for Ada Lovelace");
    const budgetInput = screen.getByLabelText("Monthly budget for Ada Lovelace");
    const saveButton = screen.getByRole("button", { name: "Save" });

    fireEvent.change(modelSelect, { target: { value: "copilot-sol-medium" } });
    fireEvent.change(budgetInput, { target: { value: "200.00" } });
    fireEvent.click(saveButton);

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(7, "200.00", "copilot-sol-medium");
    });
    expect(modelSelect).toBeDisabled();
    expect(budgetInput).toBeDisabled();

    resolveSave(true);
    await waitFor(() => {
      expect(modelSelect).toBeEnabled();
      expect(budgetInput).toBeEnabled();
      expect(budgetInput).toHaveValue("");
    });
  });

  it("CR6-08: preserves draft edits that no longer match submitted values", async () => {
    let resolveSave!: (ok: boolean) => void;
    let savePromise!: Promise<boolean>;
    const onSave = vi.fn(() => {
      savePromise = new Promise<boolean>((resolve) => {
        resolveSave = resolve;
      });
      return savePromise;
    });

    render(<AnalystsHarness onSave={onSave} lockWhileBusy={false} />);

    const modelSelect = screen.getByLabelText("Model for Ada Lovelace");
    const budgetInput = screen.getByLabelText("Monthly budget for Ada Lovelace");
    const saveButton = screen.getByRole("button", { name: "Save" });

    fireEvent.change(budgetInput, { target: { value: "200.00" } });
    fireEvent.click(saveButton);
    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(7, "200.00", "copilot-luna-xhigh");
    });

    fireEvent.change(budgetInput, { target: { value: "350.00" } });
    await act(async () => {
      resolveSave(true);
      await savePromise;
      await Promise.resolve();
    });
    expect(budgetInput).toHaveValue("350.00");
    expect(modelSelect).toHaveValue("copilot-luna-xhigh");

    fireEvent.click(saveButton);
    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(7, "350.00", "copilot-luna-xhigh");
    });

    fireEvent.change(modelSelect, { target: { value: "copilot-opus-high" } });
    await act(async () => {
      resolveSave(true);
      await savePromise;
      await Promise.resolve();
    });
    expect(budgetInput).toHaveValue("");
    expect(modelSelect).toHaveValue("copilot-opus-high");
  });

  it("CR6-09: iq-proof-admin.mjs awaits waitForResponse with navigation via Promise.all", () => {
    const scriptPath = path.resolve(import.meta.dirname, "../../../scripts/iq-proof-admin.mjs");
    const source = readFileSync(scriptPath, "utf8");
    expect(source.match(/waitForResponse\(/g)).toHaveLength(1);
    const gotoMatch = source.match(/async function gotoContext\([^)]*\)\s*\{([\s\S]*?)\n\}/);
    expect(gotoMatch).not.toBeNull();
    const gotoContextBody = gotoMatch?.[1] ?? "";
    const awaitAllPattern = new RegExp(
      [
        String.raw`\bawait\s+Promise\.all\(\[\s*page\.waitForResponse\(`,
        String.raw`[\s\S]*?await\s+page\.goto\(`,
        String.raw`[\s\S]*?await\s+park\([\s\S]*?\]\);`,
      ].join(""),
    );
    expect(gotoContextBody).toMatch(awaitAllPattern);
    expect(source).toMatch(/await\s+gotoContext\(overviewPage,/);
    expect(source).toMatch(/await\s+gotoContext\(library,/);
  });
});
