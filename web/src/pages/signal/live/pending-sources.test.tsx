import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { currentWith, serve, showLive } from "./test-helpers";

const revision = "1234567890abcdef1234567890abcdef";
const first = "GET /signal/api/admin/sources/pending?after=0";
const more =
  "Showing 200 of 260 sources: the approved ones first, then the proposed, then the paused.";

function truncated(profile: "admin" | "analyst") {
  return currentWith((snapshot) => {
    snapshot.viewer.profileType = profile;
    snapshot.viewer.role = "writer";
    snapshot.settings.sourcesMore = more;
  });
}

it("reviews paged proposals hidden from the ordinary list and refreshes after approval", async () => {
  const service = serve(truncated("admin"));
  const source = { revision, id: "207", name: "Issuer filings", kind: "Filings", by: "Ana R" };
  let approved = false;
  service.replies.set(first, () =>
    Response.json({
      sources: [{ revision, id: "205", name: "Late proposal", kind: "News", by: "Eric" }],
      more: true,
    }),
  );
  service.replies.set("GET /signal/api/admin/sources/pending?after=205", () =>
    Response.json({ sources: approved ? [] : [source], more: false }),
  );
  service.replies.set("POST /signal/api/admin/sources/207/review", () => {
    approved = true;
    return Response.json({ revision, id: "207", state: "approved" });
  });
  showLive("#/signal/main/settings/pending-sources");
  const pending = within(await screen.findByRole("region", { name: "Pending sources" }));
  expect(await pending.findByText("Late proposal")).toBeVisible();
  expect(pending.getByRole("link", { name: "View all sources" })).toHaveAttribute(
    "href",
    "#/signal/main/settings/sources",
  );
  fireEvent.click(pending.getByRole("button", { name: "Next proposals" }));
  expect(await pending.findByText("Issuer filings")).toBeVisible();
  expect(pending.getByText("Filings · Proposed by Ana R")).toBeVisible();
  fireEvent.click(pending.getByRole("button", { name: "Approve" }));
  expect(await pending.findByText("No pending sources on this page.")).toBeVisible();
  fireEvent.click(pending.getByRole("button", { name: "Previous proposals" }));
  expect(await pending.findByText("Late proposal")).toBeVisible();
  expect(service.calls).toContain("POST /signal/api/admin/sources/207/review");
});

it("shows the competing decision and refreshes the pending proposals after a conflict", async () => {
  const service = serve(truncated("admin"));
  let resolved = false;
  service.replies.set(first, () =>
    Response.json({
      sources: resolved
        ? []
        : [{ id: "9", revision, name: "Already paused", kind: "News", by: "Ada" }],
      more: false,
    }),
  );
  service.replies.set("POST /signal/api/admin/sources/9/review", (init) => {
    expect(init?.body).toBe(JSON.stringify({ revision, state: "approved" }));
    resolved = true;
    return Response.json(
      { error: "This proposal changed. Review the current pending sources before deciding." },
      { status: 409 },
    );
  });
  showLive("#/signal/main/settings/pending-sources");
  const pending = within(await screen.findByRole("region", { name: "Pending sources" }));
  expect(await pending.findByText("Already paused")).toBeVisible();
  fireEvent.click(pending.getByRole("button", { name: "Approve" }));
  expect(
    await screen.findByText(
      "This proposal changed. Review the current pending sources before deciding.",
    ),
  ).toBeVisible();
  expect(await pending.findByText("No sources are awaiting review.")).toBeVisible();
  expect(screen.queryByText("Source approved.")).toBeNull();
});

it("distinguishes a failed queue read from zero proposals and retries the read", async () => {
  const service = serve(truncated("admin"));
  service.replies.set(first, () =>
    Response.json({
      sources: [{ id: "bad", name: "Hidden", kind: "News", by: "Erin" }],
      more: false,
    }),
  );
  showLive("#/signal/main/settings/pending-sources");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Pending sources could not be loaded.",
  );
  expect(screen.queryByText("No sources are awaiting review.")).toBeNull();
  service.replies.set(first, () => Response.json({ sources: [], more: false }));
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No sources are awaiting review.")).toBeVisible();
});

it("links the complete proposal filter from a truncated Admin directory", async () => {
  const service = serve(truncated("admin"));
  showLive("#/signal/main/settings/sources");
  expect(await screen.findByRole("link", { name: "Review pending sources" })).toHaveAttribute(
    "href",
    "#/signal/main/settings/pending-sources",
  );
  expect(service.calls).not.toContain(first);
});

it("refuses the pending filter on an Analyst deep link without requesting it", async () => {
  const service = serve(truncated("analyst"));
  showLive("#/signal/main/settings/pending-sources");
  expect(await screen.findByText("Only an Admin can review pending sources")).toBeVisible();
  expect(service.calls).not.toContain(first);
});

it("keeps the ordinary truncated list available without requesting the Admin queue as an Analyst", async () => {
  const service = serve(truncated("analyst"));
  showLive("#/signal/main/settings/sources");
  await waitFor(() => expect(screen.getByText(more)).toBeVisible());
  expect(screen.queryByRole("region", { name: "Pending sources" })).toBeNull();
  expect(service.calls).not.toContain(first);
});
