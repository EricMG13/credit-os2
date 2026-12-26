import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { installIqTestCleanup, jsonReply, makeDeferred, parseRequestBody } from "./iqTestHelpers";
import NoteEditorMode from "./modes/NoteEditorMode";

installIqTestCleanup();

const note = {
  id: 12,
  rev: 3,
  title: "Liquidity and leverage",
  text: "Liquidity covers the next maturity.",
  mnpi_label: "private",
  status: "draft",
} as const;
const published = { ...note, status: "published", rev: 4 } as const;
const notesPath = "/connected/iq/notes";

function serve(body: unknown, status = 200) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(() => jsonReply(body, status));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function publishButton() {
  return screen.getByRole("button", { name: "Publish" });
}

it("preserves the no-prop Note editor heading and empty state", () => {
  render(<NoteEditorMode />);

  expect(screen.getByRole("heading", { name: "Note editor" })).toBeVisible();
  expect(
    screen.getByText("Drafting and editing research notes are unavailable in this view."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
});

it.each(["Cited", "Derived"] as const)("blocks publication for a contradicted %s pill", (kind) => {
  const fetch = serve(published);
  render(
    <NoteEditorMode
      note={note}
      claims={[
        {
          id: "leverage",
          kind,
          label: "PrimaryCo net leverage, 3.1x",
          status: "mismatch",
          detail: "The figure disagrees with its evidence.",
        },
      ]}
    />,
  );

  expect(screen.getByRole("alert")).toHaveTextContent(`${kind} PrimaryCo net leverage, 3.1x`);
  expect(screen.getByRole("alert")).toHaveTextContent("The figure disagrees with its evidence.");
  expect(publishButton()).toBeDisabled();
  fireEvent.click(publishButton());
  fireEvent.submit(screen.getByRole("form", { name: "Pre-publish checks" }));
  expect(fetch).not.toHaveBeenCalled();
});

it("blocks publication for an MNPI or entitlement issue", () => {
  const fetch = serve(published);
  render(
    <NoteEditorMode
      note={note}
      mnpiBlocked
      mnpiDetail="The intended audience cannot read private deal terms."
    />,
  );

  expect(screen.getByRole("alert")).toHaveTextContent(
    "The intended audience cannot read private deal terms.",
  );
  expect(publishButton()).toBeDisabled();
  fireEvent.click(publishButton());
  expect(fetch).not.toHaveBeenCalled();
});

it("labels prose figures and analyst overrides as unchecked and allows publication", async () => {
  const text = "Management targets ~3.5x by 2028.";
  const fetch = serve({ ...published, text });
  render(
    <NoteEditorMode
      note={{ ...note, text }}
      claims={[
        { id: "base", kind: "Cited", label: "Net leverage, 4.2x", status: "verified" },
        { id: "override", kind: "Analyst", label: "Net leverage, 3.9x", status: "unchecked" },
      ]}
    />,
  );

  expect(screen.getByText("Analyst prose — unchecked")).toBeVisible();
  expect(screen.getByText("Net leverage, 3.9x")).toBeVisible();
  expect(publishButton()).toBeEnabled();
  fireEvent.click(publishButton());

  expect(await screen.findByText("Published edition")).toBeVisible();
  expect(screen.getByText("Analyst prose — unchecked")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(
    `${notesPath}/12/publish`,
    expect.objectContaining({ method: "POST" }),
  );
  expect(parseRequestBody(fetch.mock.calls[0]?.[1])).toEqual({ rev: 3 });
});

it("keeps the unchecked badge after publishing a digit-free analyst override", async () => {
  serve(published);
  render(
    <NoteEditorMode
      note={note}
      claims={[{ id: "override", kind: "Analyst", label: "Leverage falls", status: "unchecked" }]}
    />,
  );
  fireEvent.click(publishButton());

  expect(await screen.findByText("Published edition")).toBeVisible();
  expect(screen.getByText("Analyst prose — unchecked")).toBeVisible();
});

it("keeps a published edition read-only and creates a linked draft", async () => {
  const fetch = serve({ ...note, id: 13, rev: 1, supersedes_id: 12 });
  render(<NoteEditorMode note={published} issuerId="primaryco" />);

  expect(screen.getByText(published.text)).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Create new draft revision" }));

  expect(await screen.findByRole("textbox", { name: "Note text" })).toHaveValue(note.text);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(notesPath, expect.objectContaining({ method: "POST" }));
  expect(parseRequestBody(fetch.mock.calls[0]?.[1])).toEqual({
    issuer_id: "primaryco",
    title: published.title,
    text: published.text,
    mnpi_label: "private",
    supersedes_id: published.id,
  });
});

it("shows the Signal move and starts an assessment only on explicit action", () => {
  const fetch = serve(published);
  const assess = vi.fn<(noteId: number) => void>();
  render(
    <NoteEditorMode
      note={note}
      staleness={{ deltaBps: "45", summary: "Secondary spread widened from 340 to 385 bps." }}
      onAssessImpact={assess}
    />,
  );

  expect(screen.getByText("Review suggested (+45 bps)")).toBeVisible();
  expect(screen.getByText("Secondary spread widened from 340 to 385 bps.")).toBeVisible();
  expect(assess).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Assess impact in note" }));
  expect(assess).toHaveBeenCalledExactlyOnceWith(note.id);
  expect(fetch).not.toHaveBeenCalled();
});

it.each([
  [
    "provenance_mismatch",
    "The server found a cited or derived claim that disagrees with its evidence.",
  ],
  [
    "owner_decisions_pending",
    "Publication is on hold until the owner’s publication policy is approved.",
  ],
])("announces a %s refusal and keeps that revision blocked", async (code, message) => {
  const fetch = serve({ error: code }, 422);
  render(<NoteEditorMode note={note} />);
  const policyHold = code === "owner_decisions_pending";
  const checks = screen.getByRole("form", { name: "Pre-publish checks" });
  const announcement = checks.querySelector('[aria-live="polite"]');
  if (policyHold) {
    expect(screen.getByText(message)).toBeVisible();
    expect(announcement).toBeEmptyDOMElement();
  }
  expect(publishButton()).toBeEnabled();
  fireEvent.click(publishButton());

  if (policyHold) {
    await waitFor(() => expect(announcement).toHaveTextContent(message));
    expect(screen.getAllByText(message)).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
  } else {
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  }
  expect(screen.getByText(message)).toBeVisible();
  expect(publishButton()).toBeDisabled();
  fireEvent.click(publishButton());
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("stops publication when an entitlement block arrives during a draft save", async () => {
  const save = makeDeferred();
  const fetch = vi.fn<typeof globalThis.fetch>().mockReturnValue(save.promise);
  vi.stubGlobal("fetch", fetch);
  const { rerender } = render(<NoteEditorMode note={note} />);
  const text = "Liquidity covers both 2028 maturities.";

  fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), { target: { value: text } });
  fireEvent.click(publishButton());
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(
    `${notesPath}/12`,
    expect.objectContaining({ method: "PATCH" }),
  );

  rerender(<NoteEditorMode note={note} mnpiBlocked />);
  save.resolve(Response.json({ ...note, text, rev: 4 }));
  await waitFor(() => {
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
  expect(publishButton()).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("keeps unsaved edits and uses the private label after an access update", async () => {
  const text = "Liquidity covers both 2028 maturities.";
  const fetch = serve({ ...note, text, rev: 4 });
  const { rerender } = render(<NoteEditorMode note={{ ...note, mnpi_label: "public" }} />);

  fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), { target: { value: text } });
  rerender(<NoteEditorMode note={note} />);
  expect(screen.getByRole("textbox", { name: "Note text" })).toHaveValue(text);
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));

  await waitFor(() => {
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
  expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
  expect(parseRequestBody(fetch.mock.calls[0]?.[1])).toEqual({
    rev: 3,
    title: note.title,
    text,
    mnpi_label: "private",
  });
});

it("saves a label-only change before publishing the new revision", async () => {
  const fetch = serve({ ...published, rev: 5 });
  fetch.mockImplementationOnce(() => jsonReply({ ...note, rev: 4 }));
  const { rerender } = render(<NoteEditorMode note={{ ...note, mnpi_label: "public" }} />);
  rerender(<NoteEditorMode note={note} />);
  fireEvent.click(publishButton());

  expect(await screen.findByText("Published edition")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
  const saved = parseRequestBody(fetch.mock.calls[0]?.[1]);
  expect(saved).toMatchObject({ rev: 3, mnpi_label: "private" });
  expect(parseRequestBody(fetch.mock.calls[1]?.[1])).toEqual({ rev: 4 });
});

it("allows a retry after an unavailable endpoint and submits the saved revision", async () => {
  const text = "Liquidity covers both 2028 maturities.";
  const fetch = serve({ ...published, text, rev: 5 });
  fetch
    .mockImplementationOnce(() => jsonReply({ ...note, text, rev: 4 }))
    .mockImplementationOnce(() => jsonReply({ error: "route_unavailable" }, 404));
  render(
    <NoteEditorMode
      note={note}
      claims={[{ id: "prior", kind: "Cited", label: "Prior claim", status: "verified" }]}
    />,
  );

  expect(screen.getByText("Prior claim")).toBeVisible();
  fireEvent.change(screen.getByRole("textbox", { name: "Note text" }), { target: { value: text } });
  fireEvent.click(publishButton());
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This research note action is unavailable",
  );
  expect(screen.queryByText("Published edition")).toBeNull();
  expect(screen.queryByText("Prior claim")).not.toBeInTheDocument();
  expect(publishButton()).toBeEnabled();
  fireEvent.click(publishButton());

  expect(await screen.findByText("Published edition")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(parseRequestBody(fetch.mock.calls[1]?.[1])).toEqual({ rev: 4 });
  expect(parseRequestBody(fetch.mock.calls[2]?.[1])).toEqual({ rev: 4 });
});
