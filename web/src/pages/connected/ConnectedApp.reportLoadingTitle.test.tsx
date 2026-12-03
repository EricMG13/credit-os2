import { act, cleanup, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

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

it("E3b shows the generic report title while the report page loads, then the page's own", async () => {
  const view = render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByText("library page");
  expect(document.title).toBe("Library — Credit OS");
  // The report page has not been loaded: it is still being fetched when the route changes.
  act(() => {
    view.rerender(<ConnectedApp path="/report/acme" mode="synthetic" />);
  });
  expect(screen.queryByText("report page")).toBeNull();
  expect(document.title).toBe("Credit report — Credit OS");
  await screen.findByText("report page");
  expect(document.title).toBe("Forecast — Acme — Credit OS");
});
