import { act, cleanup, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp, preloadPage } from "./ConnectedApp";

// The report page writes its own title (page and issuer), as ReportLibrary's useReportTitle does.
vi.mock("./ReportLibrary", () => ({
  ReportReader() {
    useEffect(() => {
      document.title = "Forecast — Acme — Credit OS";
    }, []);
    return <p>report page</p>;
  },
}));
vi.mock("./LibraryIndex", () => ({
  ReportLibrary() {
    return <p>library page</p>;
  },
}));

afterEach(() => {
  cleanup();
  document.title = "Credit OS";
});

it("E3b leaves a report route's title to the report page when the route changes after it loaded", async () => {
  await preloadPage("/report/acme", false);
  await preloadPage("/", false);
  const view = render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByText("library page");
  expect(document.title).toBe("Library — Credit OS");
  // The report page is already loaded, so it commits with the shell: its effect runs first and
  // the shell's own title effect runs after it.
  await act(async () => {
    view.rerender(<ConnectedApp path="/report/acme" mode="synthetic" />);
    await Promise.resolve();
  });
  expect(screen.getByText("report page")).toBeVisible();
  expect(document.title).toBe("Forecast — Acme — Credit OS");
});
