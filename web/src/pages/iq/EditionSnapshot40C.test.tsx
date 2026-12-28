import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ReaderVerifyChrome } from "../../snapshot/ReaderVerifyChrome";
import { makePayload } from "../../snapshot/components/payload.fixture";
import { analystSignature } from "../../snapshot/engines/saveFinalizedHtml";
import type { AnalystState } from "../../snapshot/types";
import type { ComponentRights } from "../connected/api/notesApi";
import EditionDistributionPanel from "./modes/EditionDistributionPanel";
import type { EditorNote } from "./modes/NoteEditorMode";

const digest = "f".repeat(64);
const note: EditorNote = {
  id: 1,
  rev: 2,
  status: "published",
  title: "Credit view",
  text: "Maturities staggered.",
  mnpi_label: "public",
};
const rights: ComponentRights = {
  display: true,
  process: true,
  quote: false,
  redistribute: false,
  export: false,
  components: [],
};

afterEach(() => {
  cleanup();
  document.querySelector(".snapshot-edition")?.remove();
});

function renderDistribution(edition: ComponentProps<typeof EditionDistributionPanel>["edition"]) {
  render(
    <EditionDistributionPanel
      edition={edition}
      rights={rights}
      isAuthor={false}
      onUnavailable={vi.fn()}
    />,
  );
}

it.each([42, "rev-42"])("shows Snapshot revision %s and discloses its SHA-256", (id) => {
  renderDistribution({ ...note, snapshot_revision_id: id, snapshot_html_sha256: digest });

  expect(screen.getByText(`Snapshot revision ${String(id)}`)).toBeVisible();
  expect(screen.getByRole("button", { name: "Download offline HTML" })).toBeDisabled();
  expect(screen.getByText(digest)).not.toBeVisible();
  fireEvent.click(screen.getByText("Snapshot trace"));
  expect(screen.getByText("Snapshot HTML SHA-256")).toBeVisible();
  expect(screen.getByText(digest)).toBeVisible();
  expect(screen.getByRole("button", { name: "Copy snapshot html sha-256" })).toBeVisible();
});

it.each([note, { ...note, snapshot_revision_id: null }, { ...note, snapshot_revision_id: " " }])(
  "omits Snapshot identity and trace without a revision ID",
  (edition) => {
    renderDistribution({ ...edition, snapshot_html_sha256: digest });

    expect(screen.queryByText(/^Snapshot revision/u)).toBeNull();
    expect(screen.queryByText("Snapshot trace")).toBeNull();
    expect(screen.queryByText(digest)).toBeNull();
  },
);

it("shows a linked revision without a trace when the hash is absent", () => {
  renderDistribution({ ...note, snapshot_revision_id: 42 });

  expect(screen.getByText("Snapshot revision 42")).toBeVisible();
  expect(screen.queryByText("Snapshot trace")).toBeNull();
});

it("shows the print banner while overrides differ from the published baseline", () => {
  const payload = makePayload();
  const asOf = payload.meta.asOf;
  const initialAnalyst: AnalystState = {
    schema: "credit-snapshot-analyst/1",
    initialMode: "reader",
    thesis: "",
    analystName: "",
    reviewDate: asOf,
    portfolios: {},
    inputs: {},
    evMultiple: null,
    equityValue: null,
    assumptions: {
      base: { deltas: {}, cashSweep: false },
      downside: { deltas: {}, cashSweep: false },
    },
    manualOverrides: { "capex:FY2025": 45 },
  };
  const edition = document.createElement("header");
  edition.className = "snapshot-edition";
  const banner = document.createElement("p");
  banner.id = "snapshot-modified-copy";
  banner.hidden = true;
  banner.textContent = "Modified copy";
  edition.append(banner);
  document.body.append(edition);

  const { unmount } = render(
    <ReaderVerifyChrome
      model={payload.model}
      initialAnalyst={initialAnalyst}
      asOf={asOf}
      publishedBaseline={analystSignature(initialAnalyst, asOf)}
      edition={edition}
    />,
  );
  const edit = (capex: number) => {
    act(() => {
      window.dispatchEvent(
        new CustomEvent<AnalystState>("credit-snapshot-analyst-change", {
          detail: { ...initialAnalyst, manualOverrides: { "capex:FY2025": capex } },
        }),
      );
    });
  };

  expect(banner.hidden).toBe(true);
  edit(60);
  expect(banner.hidden).toBe(false);
  edit(45);
  expect(banner.hidden).toBe(true);
  edit(60);
  unmount();
  expect(banner.hidden).toBe(true);
});
