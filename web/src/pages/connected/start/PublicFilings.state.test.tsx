/**
 * The SEC filings panel beside the form (publicFilingsTesting.tsx): a search on Enter that does
 * not send the step, the as-of date it needs and the files it holds filed after it, an Add the
 * form did not run, and a filing's documents shown and hidden from one control. Every expected
 * request and word is written by hand.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublicFilings } from "./PublicFilings";
import { usePublicFilings } from "./publicFilingsModel";
import { BASE, Panel, ROUTES, chooseCaesars, paths, service } from "./publicFilingsTesting";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the SEC filings panel beside the form", () => {
  it("searches on Enter inside the step's own form without sending that form", async () => {
    const log = service(ROUTES);
    const sendStep = vi.fn((event: { preventDefault: () => void }) => {
      event.preventDefault();
    });
    render(
      <form onSubmit={sendStep}>
        <Panel fetchAll={vi.fn(() => Promise.resolve(true))} />
      </form>,
    );
    expect(document.querySelectorAll("form")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
    const search = await screen.findByLabelText("Ticker, company name or CIK");
    fireEvent.change(search, { target: { value: "CZR" } });
    fireEvent.keyDown(search, { key: "Enter" });
    expect(
      await screen.findByRole("button", { name: "Use Caesars Entertainment, Inc." }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Find" }));
    expect(sendStep).not.toHaveBeenCalled();
    expect(paths(log)).toEqual([
      `GET ${BASE}/status`,
      `GET ${BASE}/search?q=CZR`,
      `GET ${BASE}/search?q=CZR`,
    ]);
  });

  it("asks for the as-of date before it lists filings", async () => {
    const log = service(ROUTES);
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} asOf="" />);
    fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
    fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
      target: { value: "CZR" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use Caesars Entertainment, Inc." }));
    expect(
      await screen.findByText("Set the as-of date first: filings filed after it are not offered."),
    ).toBeVisible();
    expect(paths(log)).toEqual([`GET ${BASE}/status`, `GET ${BASE}/search?q=CZR`]);
  });

  it("says when another action of the form kept Add from running", async () => {
    service(ROUTES);
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(false))} />);
    const list = await chooseCaesars();
    fireEvent.click(within(list).getAllByRole("checkbox")[1] as HTMLElement); // the 8-K
    fireEvent.click(screen.getByRole("button", { name: "Add 1 selection" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Nothing was added: another action was running. Add again.",
    );
  });

  it("hides a filing's documents again from the same control, which keeps focus", async () => {
    service(ROUTES);
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    await chooseCaesars();
    const show = screen.getByRole("button", {
      name: "Show the documents of 8-K · filed 2026-10-27",
    });
    fireEvent.click(show);
    expect(
      await screen.findByRole("list", { name: "Documents of 8-K · filed 2026-10-27" }),
    ).toBeVisible();
    const hide = screen.getByRole("button", {
      name: "Hide the documents of 8-K · filed 2026-10-27",
    });
    expect(hide).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(hide);
    expect(screen.queryByRole("list", { name: "Documents of 8-K · filed 2026-10-27" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Show the documents of 8-K · filed 2026-10-27" }),
    ).toHaveAttribute("aria-expanded", "false");
  });
});

describe("a fetched filing and the as-of date", () => {
  function Held({ asOf }: { asOf: string }) {
    const view = usePublicFilings({
      asOf,
      busy: false,
      held: [{ name: "SEC 8-K 2026-10-27 EX-99.1 ex991.htm", filed: "2026-10-27" }],
      fetchAll: () => Promise.resolve(true),
    });
    return <PublicFilings view={view} />;
  }

  it("says a file filed after the as-of date is refused at review, and is quiet otherwise", () => {
    const { rerender } = render(<Held asOf="2026-11-30" />);
    expect(screen.queryByRole("alert")).toBeNull();
    rerender(<Held asOf="2026-10-01" />);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Filed after the as-of date 2026-10-01: SEC 8-K 2026-10-27 EX-99.1 ex991.htm (filed " +
        "2026-10-27). Remove it from the documents, or set a later as-of date; the review " +
        "refuses it.",
    );
  });

  it("offers no listing made for another as-of date", async () => {
    service(ROUTES);
    const { rerender } = render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    await chooseCaesars();
    rerender(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} asOf="" />);
    expect(screen.queryByRole("list", { name: "Filings" })).toBeNull();
    expect(
      screen.getByText("Set the as-of date first: filings filed after it are not offered."),
    ).toBeVisible();
  });
});
