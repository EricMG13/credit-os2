import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import PublishedShelf from "./PublishedShelf";
import type { PublishedItem } from "./PublishedShelf";

const items = [
  {
    kind: "Desk View",
    issuer: "Northbridge",
    author: "Ada Shah",
    coverageOwner: true,
    publishedAt: "2026-12-22T14:20:00Z",
    edition: "Edition 2",
    href: "/report/northbridge#overview",
  },
  {
    kind: "Published Research Note",
    issuer: "Ashfield",
    author: "Mina Park",
    publishedAt: "2026-12-23",
    edition: "Edition 1",
    href: "/iq/s/d2da5db2c3b248b6a768f5d64fe3667d",
  },
  {
    kind: "Credit Snapshot Edition",
    issuer: "Claremont",
    author: "Ezra Bell",
    publishedAt: "2026-12-21T23:58:00Z",
    edition: "Edition 3",
    href: "/connected/deliverables/snapshot/3",
  },
] as const satisfies readonly PublishedItem[];

afterEach(cleanup);

it("identifies each publication and links directly to it", () => {
  render(<PublishedShelf items={items} />);
  const shelf = within(screen.getByRole("list", { name: "Published deliverables" }));
  expect(shelf.getAllByRole("listitem")).toHaveLength(3);
  expect(shelf.getAllByText("Coverage Owner")).toHaveLength(1);
  const desk = shelf.getByRole("heading", { name: "Northbridge" }).closest("li");
  expect(desk).toContainElement(shelf.getByText("Ada Shah"));
  expect(desk).toContainElement(shelf.getByText("Coverage Owner"));
  expect(shelf.getByText("22 Dec 2026")).toHaveAttribute("datetime", "2026-12-22T14:20:00Z");
  expect(shelf.getByText("Edition 2")).toBeVisible();
  const deskLink = shelf.getByRole("link", { name: "Desk View for Northbridge, Edition 2" });
  expect(deskLink).toHaveAttribute("href", "/report/northbridge#overview");
  expect(
    shelf.getByRole("link", { name: "Published Research Note for Ashfield, Edition 1" }),
  ).toHaveAttribute("href", "/iq/s/d2da5db2c3b248b6a768f5d64fe3667d");
  const snapshotLink = shelf.getByRole("link", {
    name: "Credit Snapshot Edition for Claremont, Edition 3",
  });
  expect(snapshotLink).toHaveAttribute("href", "/connected/deliverables/snapshot/3");
});

it("shows the empty state when there are no published deliverables", () => {
  render(<PublishedShelf items={[]} />);
  expect(screen.getByText("No published deliverables yet.")).toBeVisible();
  expect(screen.queryByRole("link")).toBeNull();
});

it.each(["http://example.test/edition/2", "https://example.test/edition/2"])(
  "links to a publication at %s",
  (href) => {
    render(<PublishedShelf items={[{ ...items[0], href }]} />);
    expect(screen.getByRole("link")).toHaveAttribute("href", href);
  },
);

it.each(["javascript:", "data:", "//example.test/edition/2", "/\t\\example.test", "https://"])(
  "shows the publication as text when its link is invalid (%s)",
  (href) => {
    render(<PublishedShelf items={[{ ...items[0], href }]} />);
    expect(screen.getByText("Desk View")).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
  },
);
