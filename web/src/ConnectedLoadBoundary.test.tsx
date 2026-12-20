import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedLoadBoundary } from "./ConnectedLoadBoundary";

function FailedPage(): never {
  throw new Error("page chunk unavailable");
}

function MaybeFail({ fail }: { fail: boolean }) {
  if (fail) throw new Error("lazy route failed after mount");
  return <p>Healthy route</p>;
}

describe("connected application chunk loading", () => {
  it("shows an accessible failure and reloads the current route on request", async () => {
    const reload = vi.fn();
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      render(
        <ConnectedLoadBoundary reload={reload}>
          <FailedPage />
        </ConnectedLoadBoundary>,
      );

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "This page could not be loaded. Reload to try again.",
      );
      const reloadButton = screen.getByRole("button", { name: "Reload page" });
      expect(reloadButton).toHaveFocus();
      expect(errors).toHaveBeenCalledWith(
        "ConnectedLoadBoundary caught a render failure",
        expect.objectContaining({ message: "page chunk unavailable" }),
        expect.objectContaining({
          componentStack: expect.stringContaining("FailedPage") as string,
        }),
      );
      fireEvent.click(reloadButton);
      expect(reload).toHaveBeenCalledOnce();
    } finally {
      errors.mockRestore();
    }
  });

  it("logs and moves focus to Reload page when transitioning from healthy to failed", () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const { rerender } = render(
        <ConnectedLoadBoundary>
          <MaybeFail fail={false} />
        </ConnectedLoadBoundary>,
      );
      expect(screen.getByText("Healthy route")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Reload page" })).toBeNull();

      rerender(
        <ConnectedLoadBoundary>
          <MaybeFail fail />
        </ConnectedLoadBoundary>,
      );

      const reloadButton = screen.getByRole("button", { name: "Reload page" });
      expect(reloadButton).toHaveFocus();
      expect(errors).toHaveBeenCalledWith(
        "ConnectedLoadBoundary caught a render failure",
        expect.objectContaining({ message: "lazy route failed after mount" }),
        expect.objectContaining({
          componentStack: expect.stringContaining("MaybeFail") as string,
        }),
      );
    } finally {
      errors.mockRestore();
    }
  });
});
