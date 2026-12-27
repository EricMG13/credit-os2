import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  notesApi,
  savePendingPublish,
  type Note,
  type PublicationReceipt,
  type PublishPreviewReply,
  type TypedResultAttachmentWire,
} from "../connected/api/notesApi";
import type { CohortComparisonPayload, JointComparisonPayload } from "./apiV2";
import {
  installIqTestCleanup,
  jsonReply,
  makeDeferred,
  mockFetch,
  parseRequestBody,
  urlOf,
} from "./iqTestHelpers";
import NoteEditorMode from "./modes/NoteEditorMode";
import PublishedMode from "./modes/PublishedMode";

installIqTestCleanup();

const NOTES = "/connected/iq/notes";
const DETAIL = NOTES + "/24";
const PREVIEW = DETAIL + "/publish-preview?";
const FULL_PREVIEW = PREVIEW + "rev=3&eligible_rows_only=0";
const PUBLISH = DETAIL + "/publish";
const STORAGE_KEY = "credit-os:note-publish:24";
const PUBLISHED_AT = "2026-12-27T16:44:31Z";
const POLICY_DIGEST = "a".repeat(64);
const CONTENT_DIGEST = "b".repeat(64);
const PREVIEW_DIGEST = "c".repeat(64);
const NEXT_DIGEST = "d".repeat(64);

const draft: Note = {
  id: 24,
  rev: 3,
  title: "Leverage outlook",
  text: "Liquidity covers the next maturity.",
  status: "draft",
  mnpi_label: "public",
  supersedes_id: null,
  snapshot_revision_id: null,
  snapshot_html_sha256: null,
};
const proof: PublishPreviewReply = {
  authorityState: "d04a_controlled_proof",
  authorityReasons: [],
  resolverStatus: "ready",
  eligible: true,
  blockingReasons: [],
  claims: [],
  unsupportedOperations: [],
  omittedOperations: [],
  canPreviewEligibleRowsOnly: false,
  advisories: [],
  uncheckedProse: false,
  intendedAudience: [7, 9],
  availableAudience: [
    { id: 7, label: "Mina Patel" },
    { id: 9, label: "Owen Cole" },
  ],
  previewDigest: PREVIEW_DIGEST,
  trace: {
    policyDigest: POLICY_DIGEST,
    contentDigest: CONTENT_DIGEST,
    buildSha: "f".repeat(40),
    venue: "d04a-isolated-proof",
    pins: [{ digest: "e".repeat(64) }],
  },
};
const omitted = [
  { id: "median-a", operation: "median", label: "Cohort median" },
  { id: "line-a", operation: "fitted_line", label: "Trend line" },
];
const omissionBanner = "Eligible source rows only — omitted unsupported operations:";

afterEach(() => {
  sessionStorage.removeItem(STORAGE_KEY);
});

function delivered(
  source: Note,
  operationId: string,
  changes: Partial<PublicationReceipt> = {},
): Note {
  return {
    ...source,
    rev: source.rev + 1,
    status: "published",
    publicationStatus: "published",
    publicationReceipt: {
      authorId: 7,
      publishedAt: PUBLISHED_AT,
      eligibleRowsOnly: false,
      omittedOperations: [],
      intendedAudience: [7, 9],
      trace: {
        operationId,
        policyDigest: POLICY_DIGEST,
        contentDigest: CONTENT_DIGEST,
        pins: proof.trace.pins,
      },
      ...changes,
    },
  };
}

const publish = () => screen.getByRole("button", { name: "Publish" });
const edit = (note = draft) =>
  render(<NoteEditorMode note={note} noteWritesEnabled publishPreviewEnabled />);
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("explains Held in the live preview before offering publication", async () => {
  mockFetch((input, init) => {
    expect(urlOf(input)).toBe(FULL_PREVIEW);
    expect(init?.method).toBe("GET");
    expect(init?.body).toBeUndefined();
    return jsonReply({
      ...proof,
      authorityState: "held",
      authorityReasons: ["owner_decisions_pending"],
      eligible: false,
      intendedAudience: [7],
      availableAudience: [proof.availableAudience[0]],
    });
  });
  edit();
  expect(
    await screen.findByText(
      "Publication is on hold until an owner-signed publication policy and activation record apply.",
    ),
  ).toBeVisible();
  expect(publish()).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Pre-publish checks" }));
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("requires a saved revision and a fresh preview digest after editing", async () => {
  const text = "Liquidity has improved since the last review.";
  const saved = { ...draft, rev: 4, text };
  const preview = makeDeferred();
  mockFetch((input, init) => {
    const body = parseRequestBody(init) as { rev: number; operation_id: string };
    switch (urlOf(input)) {
      case FULL_PREVIEW:
        return jsonReply(proof);
      case PREVIEW + "rev=4&eligible_rows_only=0":
        return preview.promise;
      case DETAIL:
        expect(init?.method).toBe("PATCH");
        expect(body).toEqual({ rev: 3, title: draft.title, text, mnpi_label: draft.mnpi_label });
        return jsonReply(saved);
      case PUBLISH:
        expect(body).toEqual({
          rev: 4,
          operation_id: body.operation_id,
          eligible_rows_only: false,
          intended_audience: [7, 9],
          preview_digest: NEXT_DIGEST,
        });
        return jsonReply(delivered(saved, body.operation_id));
      default:
        throw new Error("Unexpected request " + urlOf(input));
    }
  });
  edit();
  await waitFor(() => expect(publish()).toBeEnabled());
  fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), { target: { value: text } });
  expect(
    screen.getByText("Save draft to refresh pre-publish checks before publishing."),
  ).toHaveAttribute("role", "status");
  expect(publish()).toBeDisabled();
  click("Save draft");
  expect(await screen.findByText("Checking publication readiness…")).toBeVisible();
  expect(publish()).toBeDisabled();
  act(() => {
    preview.resolve(Response.json({ ...proof, previewDigest: NEXT_DIGEST }));
  });
  await waitFor(() => expect(publish()).toBeEnabled());
  fireEvent.click(publish());
  expect(await screen.findByText("Published edition")).toBeVisible();
});

it("confirms the selected proof audience and keeps publication trace behind its disclosure", async () => {
  mockFetch((input, init) => {
    const path = urlOf(input);
    if (path === FULL_PREVIEW) return jsonReply(proof);
    if (path === FULL_PREVIEW + "&intended_audience=7") {
      return jsonReply({ ...proof, intendedAudience: [7], previewDigest: NEXT_DIGEST });
    }
    expect(path).toBe(PUBLISH);
    const body = parseRequestBody(init) as { operation_id: string };
    expect(body.operation_id).toMatch(/^[a-f0-9-]{36}$/u);
    expect(body).toEqual({
      rev: 3,
      operation_id: body.operation_id,
      intended_audience: [7],
      eligible_rows_only: false,
      preview_digest: NEXT_DIGEST,
    });
    expect(JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "null") as unknown).toEqual({
      noteId: 24,
      operationId: body.operation_id,
      expectedRev: 3,
      intendedAudience: [7],
      eligibleRowsOnly: false,
      previewDigest: NEXT_DIGEST,
    });
    return jsonReply(delivered(draft, body.operation_id, { intendedAudience: [7] }));
  });
  edit();
  expect(await screen.findByText("Controlled proof (D04a)")).toBeVisible();
  const audience = within(screen.getByRole("group", { name: "Intended audience" }));
  expect(audience.getByRole("checkbox", { name: "Mina Patel" })).toBeChecked();
  const owen = audience.getByRole("checkbox", { name: "Owen Cole" });
  expect(owen).toBeChecked();
  fireEvent.click(owen);
  expect(await screen.findByRole("checkbox", { name: "Mina Patel" })).toBeDisabled();
  expect(screen.getByRole("checkbox", { name: "Owen Cole" })).not.toBeChecked();
  fireEvent.click(publish());

  expect(await screen.findByText("Published edition")).toBeVisible();
  const trace = screen.getByText("Publication trace");
  const payload = screen.getByText(new RegExp(CONTENT_DIGEST));
  expect(trace.parentElement).not.toHaveAttribute("open");
  expect(payload).not.toBeVisible();
  expect(payload).toHaveTextContent(POLICY_DIGEST);
  expect(payload).toHaveTextContent(/"operationId": "[a-f0-9-]{36}"/u);
  fireEvent.click(trace);
  expect(payload).toBeVisible();
  expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
});

it("requires an explicit eligible-rows-only preview and keeps the draft untouched", async () => {
  mockFetch((input, init) => {
    const path = urlOf(input);
    if (path === FULL_PREVIEW) {
      return jsonReply({
        ...proof,
        eligible: false,
        canPreviewEligibleRowsOnly: true,
        unsupportedOperations: omitted.map((item) => ({
          ...item,
          reason: "Outside v2 policy",
        })),
      });
    }
    if (path === PREVIEW + "rev=3&eligible_rows_only=1") {
      return jsonReply({ ...proof, omittedOperations: omitted, previewDigest: NEXT_DIGEST });
    }
    expect(path).toBe(PUBLISH);
    const body = parseRequestBody(init) as { operation_id: string };
    expect(body).toEqual({
      rev: 3,
      operation_id: body.operation_id,
      intended_audience: [7, 9],
      eligible_rows_only: true,
      preview_digest: NEXT_DIGEST,
    });
    return jsonReply(
      delivered(draft, body.operation_id, {
        eligibleRowsOnly: true,
        omittedOperations: omitted,
      }),
    );
  });
  edit();
  const warning = await screen.findByRole("alert");
  expect(warning).toHaveTextContent(
    "Unsupported derived operations cannot be published under the v2 policy.",
  );
  expect(warning).toHaveTextContent("Cohort median (median)");
  expect(warning).toHaveTextContent("Trend line (fitted_line)");
  expect(publish()).toBeDisabled();
  const rowsOnly = "Preview eligible source rows only";
  click(rowsOnly);
  expect(await screen.findByText(omissionBanner)).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Note text" })).toHaveValue(draft.text);
  click("Return to full draft preview");
  await screen.findByRole("button", { name: rowsOnly });
  expect(publish()).toBeDisabled();
  click(rowsOnly);
  await waitFor(() => expect(publish()).toBeEnabled());
  fireEvent.click(publish());
  expect(await screen.findByText("Published edition")).toBeVisible();
  expect(screen.getByText("Trend line (fitted_line)")).toBeVisible();
});

const WITHHELD = "Omitted from eligible-rows-only publication (median is outside v2 policy)";
const dimensions = {
  metric: "Net leverage",
  period: "FY2025",
  unit: "x",
  definition: "net",
  currency: null,
  scale: null,
  instrumentScope: "issuer",
};
const projected: CohortComparisonPayload = {
  order: "neutral",
  basis: {
    ...dimensions,
    quantityFamily: "ratio",
    subjectIssuerId: "issuer-a",
    expectedInstruments: {},
  },
  cohortMembers: ["issuer-a", "issuer-b"],
  rows: [
    {
      ...dimensions,
      issuerId: "issuer-a",
      issuerName: "Alder Foods",
      value: "4.2",
      display: "4.2x",
      instrumentId: null,
      sourceRef: "annual-filing",
      eligible: true,
      exclusionReason: null,
      flag: null,
    },
  ],
  subjectIncluded: { median: null, withheld: true, withheldReason: WITHHELD, includedCount: 2 },
  peersOnly: { median: null, withheld: true, withheldReason: WITHHELD, includedCount: 1 },
};
const joint: JointComparisonPayload = {
  answer: "The issuers have similar leverage.",
  cohortMembers: projected.cohortMembers,
  parentResults: [],
  orderOfNames: "neutral",
  comparison: projected,
};

it.each(["direct", "joint"] as const)(
  "renders a reloaded projected %s comparison without medians",
  async (variant) => {
    const attachment: TypedResultAttachmentWire = {
      kind: "comparison",
      variant,
      resultId: "private-result-id",
      resultVersion: 2,
      stepId: null,
      structured: variant === "direct" ? projected : joint,
      sourcePins: proof.trace.pins,
      claimBinding: { omittedOperations: ["median"] },
    };
    const edition = {
      ...delivered(draft, "op-projected", {
        eligibleRowsOnly: true,
        omittedOperations: omitted.slice(0, 1),
      }),
      entries: [
        {
          id: 5,
          author_id: 7,
          source_session_id: null,
          source_message_id: null,
          source_label: "public",
          verification_state: "unchecked",
          body: "",
          created_at: PUBLISHED_AT,
          typed_result: attachment,
        },
      ],
    };
    mockFetch((input) => {
      expect(urlOf(input)).toBe(DETAIL);
      return jsonReply(edition);
    });
    edit(await notesApi.get(24));
    const comparison = within(screen.getByRole("region", { name: "Kept comparison" }));
    const pills = comparison.getAllByText(WITHHELD);
    expect(pills).toHaveLength(2);
    for (const pill of pills) {
      expect(pill).toBeVisible();
      expect(pill).toHaveClass("bg-pastel-amber-fill", "text-pastel-amber-ink");
    }
    expect(comparison.getByText("4.2x")).toBeVisible();
    expect(comparison.queryByText(/4\.35x|4\.5x/u)).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
    expect(fetch).toHaveBeenCalledTimes(1);
  },
);

it.each(["publication_recorded_delivery_pending", "published"] as const)(
  "replays the complete interrupted publish payload after reload (%s)",
  async (status) => {
    let recovered: Note | undefined;
    const attempts: unknown[] = [];
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    mockFetch((input, init) => {
      const path = urlOf(input);
      if (path === FULL_PREVIEW) return jsonReply(proof);
      if (path === DETAIL) return jsonReply(recovered);
      expect(path).toBe(PUBLISH);
      const body = parseRequestBody(init) as { operation_id: string };
      attempts.push(body);
      const committed = delivered(draft, body.operation_id);
      if (attempts.length === 1) {
        recovered =
          status === "published"
            ? committed
            : {
                ...committed,
                publicationStatus: status,
                pendingOperationId: body.operation_id,
                publicationReceipt: null,
              };
        return Promise.reject(new TypeError("Connection closed before confirmation"));
      }
      return jsonReply({ ...committed, replayed: true });
    });
    const { unmount } = edit();
    await waitFor(() => expect(publish()).toBeEnabled());
    fireEvent.click(publish());
    expect(await screen.findByRole("alert")).toHaveTextContent("The research note action failed.");
    unmount();
    edit(await notesApi.get(24));
    expect(screen.getByText("Publication recorded — receipt pending")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
    click("Complete receipt");
    expect(await screen.findByText("Published edition")).toBeVisible();
    expect(attempts).toHaveLength(2);
    expect(attempts[0]).toEqual({
      rev: 3,
      operation_id: expect.any(String) as unknown,
      intended_audience: [7, 9],
      eligible_rows_only: false,
      preview_digest: PREVIEW_DIGEST,
    });
    expect(attempts[1]).toEqual(attempts[0]);
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
  },
);

it("clears a refused confirmation and refreshes the now-held draft", async () => {
  let refused = false;
  mockFetch((input) => {
    if (urlOf(input) === FULL_PREVIEW) {
      return jsonReply(refused ? { ...proof, authorityState: "held", eligible: false } : proof);
    }
    expect(urlOf(input)).toBe(PUBLISH);
    refused = true;
    return jsonReply({ error: "owner_decisions_pending" }, 422);
  });
  edit();
  await waitFor(() => expect(publish()).toBeEnabled());
  fireEvent.click(publish());
  await waitFor(() =>
    expect(screen.getByRole("alert")).toHaveTextContent("Publication is on hold"),
  );
  expect(publish()).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Complete receipt" })).toBeNull();
  expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
});

it("clears a stored attempt when the reloaded edition has terminally withheld delivery", () => {
  const operationId = "withheld-operation";
  expect(
    savePendingPublish({
      noteId: draft.id,
      operationId,
      expectedRev: draft.rev,
      intendedAudience: [7, 9],
      eligibleRowsOnly: false,
      previewDigest: PREVIEW_DIGEST,
    }),
  ).toBe(true);
  edit({
    ...delivered(draft, operationId),
    publicationStatus: "publication_recorded_delivery_withheld",
  });
  expect(
    screen.getByText("Publication recorded — delivery withheld due to changed access rights."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Complete receipt" })).toBeNull();
  expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
});

it("lists authorised editions, delivery states and dates without exposing trace", async () => {
  const published = delivered(draft, "internal-operation-id");
  const select = vi.fn<(id: number) => void>();
  mockFetch((input) => {
    expect(urlOf(input)).toBe(NOTES);
    return jsonReply({
      notes: [
        { ...draft, title: "Unpublished draft" },
        published,
        {
          ...published,
          id: 25,
          title: "Awaiting delivery",
          publicationStatus: "publication_recorded_delivery_pending",
        },
        {
          ...published,
          id: 26,
          title: "Delivery stopped",
          publicationStatus: "publication_recorded_delivery_withheld",
        },
      ],
    });
  });
  render(<PublishedMode onSelectNote={select} />);
  const row = (await screen.findByRole("heading", { name: draft.title })).closest("li");
  expect(row).toHaveTextContent("Published edition");
  expect(row?.querySelector("time")).toHaveAttribute("datetime", PUBLISHED_AT);
  expect(screen.getByText("Receipt pending")).toBeVisible();
  expect(screen.getByText("Delivery withheld")).toBeVisible();
  expect(screen.queryByText("Unpublished draft")).toBeNull();
  expect(screen.queryByText(new RegExp("internal-operation-id|" + CONTENT_DIGEST))).toBeNull();
  if (!row) throw new Error("Missing published edition list item");
  fireEvent.click(within(row).getByRole("button", { name: "Open edition" }));
  expect(select).toHaveBeenCalledExactlyOnceWith(24);
});

it.each([
  [200, "No published editions."],
  [503, "Published editions are unavailable."],
] as const)("distinguishes an empty edition list from HTTP %s", async (status, message) => {
  mockFetch(() =>
    jsonReply(status === 200 ? { notes: [] } : { error: "notes_unavailable" }, status),
  );
  render(<PublishedMode />);
  expect(await screen.findByText(message)).toBeVisible();
});
