// E3b: leaving the report for a page whose title the shell writes. The mocked report page calls the real useReportTitle.
import { act, cleanup, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp, preloadPage } from "./ConnectedApp";
import type * as ReportLibraryModule from "./ReportLibrary";
type ReportLibraryModule = typeof ReportLibraryModule;
vi.mock("./ReportLibrary", async () => {
  const actual = await vi.importActual<ReportLibraryModule>("./ReportLibrary");
  return {
    ReportReader({ id }: { id: string }) {
      actual.useReportTitle(id, "Forecast");
      return <p>report {id}</p>;
    },
  };
});
vi.mock("./LibraryIndex", () => ({
  ReportLibrary() {
    useEffect(() => {
      document.title = "Library — Credit OS";
    }, []);
    return <p>library page</p>;
  },
}));
afterEach(() => {
  cleanup();
});
async function go(path: string) {
  await preloadPage("/report/acme", false);
  await preloadPage("/", false);
  await preloadPage(path, false);
  const v = render(<ConnectedApp path="/report/acme" mode="synthetic" />);
  await screen.findByText("report acme");
  expect(document.title).toBe("Forecast — acme — Credit OS");
  await act(async () => {
    v.rerender(<ConnectedApp path={path} mode="synthetic" />);
    await Promise.resolve();
  });
  return document.title;
}
it("issuer change", async () => {
  expect(await go("/report/beta")).toBe("Forecast — beta — Credit OS");
});
it("library", async () => {
  expect(await go("/")).toBe("Library — Credit OS");
});
it("help", async () => {
  expect(await go("/help")).toBe("Help — Credit OS");
});
it("missing", async () => {
  expect(await go("/nope/x")).toBe("Page not found — Credit OS");
});
it("landing", async () => {
  expect(await go("/landing")).toBe("Platform overview — Credit OS");
});
