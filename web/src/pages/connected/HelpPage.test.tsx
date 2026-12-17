import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { HelpPage } from "./HelpPage";

afterEach(cleanup);

it("takes a colleague from Help to the Library, run setup and hosted Signal", () => {
  render(<HelpPage signal readOnly={false} />);
  const report = within(screen.getByRole("region", { name: "Read an issuer report" }));
  const libraryLink = report.getByRole("link", { name: "Library" });
  expect(libraryLink).toHaveAttribute("href", "/");
  expect(libraryLink).toHaveClass("min-h-8");
  expect(report.getByText(/Open in Evidence/)).toBeVisible();
  expect(report.getByText(/Open Deliverables/)).toBeVisible();
  const run = within(screen.getByRole("region", { name: "Prepare an issuer run" }));
  const startLink = run.getByRole("link", { name: "Start a run" });
  expect(startLink).toHaveAttribute("href", "/start");
  expect(startLink).toHaveClass("min-h-8");
  const activityLink = run.getByRole("link", { name: "Run activity" });
  expect(activityLink).toHaveAttribute("href", "/runs");
  expect(activityLink).toHaveClass("min-h-8");
  expect(run.getByText(/Check the summary and any limits that need a decision\./)).toBeVisible();
  expect(
    run.getByText(
      /Approve the summary, select Submit and confirm\. A live run calls the configured model provider\. A no-cost test makes no paid provider calls\./,
    ),
  ).toBeVisible();
  expect(run.queryByText(/spending cap|reviewed cap/i)).toBeNull();
  const signalLink = screen.getByRole("link", { name: "Signal" });
  expect(signalLink).toHaveAttribute("href", "/signal");
  expect(signalLink).toHaveClass("min-h-8");
  expect(screen.getByText(/With a signed-in profile, open/)).toBeVisible();
  const notificationsLink = screen.getByRole("link", { name: "Notifications" });
  expect(notificationsLink).toHaveAttribute("href", "/signal#/signal/main/settings/notifications");
  expect(notificationsLink).toHaveClass("min-h-8");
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

it("provides a search filter box, Credit OS glossary, and clear local auto-sign-in guidance", () => {
  render(<HelpPage signal readOnly={false} />);

  const search = screen.getByRole("searchbox", { name: "Filter help topics" });
  expect(search).toHaveAttribute("placeholder", "Filter topics and glossary");
  expect(search).toBeVisible();
  expect(search.className).toMatch(/\bmin-h-8\b/);

  const glossary = within(screen.getByRole("region", { name: "Glossary" }));
  expect(glossary.getByText("RV book")).toBeVisible();
  expect(glossary.getByText("Clearance")).toBeVisible();
  expect(glossary.getByText("Watchlist")).toBeVisible();
  expect(glossary.getByText("Status pills [R] [F] [C] [M] [S]")).toBeVisible();
  expect(
    glossary.getByText(/\[C\] Covenants and legal terms.*\[M\] Market pricing match \(RV book\)/),
  ).toBeVisible();

  expect(screen.getByText(/Local work-PC mode signs this device in automatically/i)).toBeVisible();

  fireEvent.change(search, { target: { value: "glossary-miss-xyz" } });
  expect(screen.getByText(/No help topics match/i)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Read an issuer report" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
  expect(screen.getByRole("region", { name: "Read an issuer report" })).toBeVisible();

  fireEvent.change(search, { target: { value: "spending cap" } });
  expect(screen.getByText(/No help topics match/i)).toBeVisible();
  fireEvent.change(search, { target: { value: "RV book" } });
  expect(screen.getByRole("region", { name: "Glossary" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Follow an issuer in Signal" })).toBeNull();
});

it.each(["passcode", "invite", "invite code"])(
  "finds current hosted access guidance for %s",
  (query) => {
    render(<HelpPage signal readOnly={false} />);

    fireEvent.change(screen.getByRole("searchbox"), { target: { value: query } });
    const access = within(screen.getByRole("region", { name: "Sign-in & local work-PC mode" }));
    expect(
      access.getByText(
        "Use your work email and personal passcode to sign in. An Admin sends your one-time invite and can reset your access.",
      ),
    ).toBeVisible();
    expect(access.getByText(/automatically using the local profile/)).toBeVisible();
    expect(access.queryByText(/Microsoft/i)).toBeNull();
    expect(screen.queryByRole("region", { name: "Read an issuer report" })).toBeNull();
  },
);

it("returns only relevant glossary entries for a particular term", () => {
  render(<HelpPage signal readOnly={false} />);

  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Clearance" } });
  const glossary = within(screen.getByRole("region", { name: "Glossary" }));
  expect(glossary.getByText("Clearance")).toBeVisible();
  expect(glossary.getAllByRole("term")).toHaveLength(1);
});

it("describes the Library pills and how the market file is configured", () => {
  render(<HelpPage signal readOnly={false} />);

  const glossary = within(screen.getByRole("region", { name: "Glossary" }));
  const legend = glossary.getByText(/Readiness indicators on Library rows/);
  expect(legend).toHaveTextContent(/partial/i);
  expect(legend).toHaveTextContent(/withheld/i);
  expect(legend).toHaveTextContent(/unavailable/i);
  expect(legend).toHaveTextContent(/7 days/);
  expect(
    glossary.getByText(/An Admin sets its file path in Settings under Market file/),
  ).toBeVisible();
});

it("U10 review names the Market file role and subject of saved Watchlists accurately", () => {
  render(<HelpPage signal readOnly />);
  const glossary = within(screen.getByRole("region", { name: "Glossary" }));
  const workbook = glossary.getByText("RV book").nextElementSibling;
  expect.soft(workbook).toHaveTextContent(/\b(?:an Admin|Admins)\b/i);
  expect.soft(workbook).toHaveTextContent(/Settings.*Market file/i);
  const watchlist = glossary.getByText("Watchlist").nextElementSibling;
  expect.soft(watchlist).toHaveTextContent(/\bissuers?\b/i);
  expect.soft(watchlist).toHaveTextContent(/\binstruments?\b/i);
  expect.soft(watchlist).toHaveTextContent(/Coverage/i);
  expect.soft(watchlist).toHaveTextContent(/Signal/i);
});

it("U10 review matches individual glossary entries for partial title queries", () => {
  render(<HelpPage signal readOnly={false} />);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "loss" } });
  expect(screen.queryByText("RV book")).toBeNull();
  expect(screen.queryByText("Watchlist")).toBeNull();

  fireEvent.change(search, { target: { value: "glossary" } });
  const glossary = within(screen.getByRole("region", { name: "Glossary" }));
  expect(glossary.getByText("RV book")).toBeVisible();
  expect(glossary.getByText("Watchlist")).toBeVisible();
});
