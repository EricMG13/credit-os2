import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { HelpPage } from "./HelpPage";

afterEach(cleanup);

it("takes a colleague from Help to the Library, run setup and hosted Signal", () => {
  render(<HelpPage signal readOnly={false} />);
  const report = within(screen.getByRole("region", { name: "Read an issuer report" }));
  expect(report.getByRole("link", { name: "Library" })).toHaveAttribute("href", "/");
  expect(report.getByText(/Open in Evidence/)).toBeVisible();
  expect(report.getByText(/Open Deliverables/)).toBeVisible();
  const run = within(screen.getByRole("region", { name: "Prepare an issuer run" }));
  expect(run.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", "/start");
  expect(run.getByRole("link", { name: "Run activity" })).toHaveAttribute("href", "/runs");
  expect(run.getByText(/Approve the summary, select Submit and confirm/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Signal" })).toHaveAttribute("href", "/signal");
  expect(screen.getByText(/With a signed-in profile, open/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Notifications" })).toHaveAttribute(
    "href",
    "/signal#/signal/main/settings/notifications",
  );
});

it.each([
  { readOnly: true, signal: true },
  { readOnly: true, signal: false },
  { readOnly: false, signal: false },
])("only offers destinations available with readOnly=$readOnly and signal=$signal", (mode) => {
  render(<HelpPage {...mode} />);
  expect(screen.getByRole("link", { name: "Library" })).toHaveAttribute("href", "/");
  expect(screen.queryByRole("link", { name: "Signal" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Notifications" })).toBeNull();
  expect(screen.getByText(/Signal is unavailable here/)).toBeVisible();
  if (mode.readOnly) {
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Run activity" })).toBeNull();
    expect(screen.getByText(/Submit are unavailable in this read-only preview/)).toBeVisible();
  } else {
    expect(screen.getByRole("link", { name: "Start a run" })).toBeVisible();
  }
});
