import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ArtifactDownloads } from "./ArtifactDownloads";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("offers Try again when the service cannot be reached, and a retry shows the files", async () => {
  const fetchMock = vi
    .fn()
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValue(
      new Response(JSON.stringify({ files: [{ label: "HTML Model", href: "/files/model.html" }] })),
    );
  vi.stubGlobal("fetch", fetchMock);
  render(<ArtifactDownloads folder="retry-run" />);
  expect(await screen.findByText(/The service cannot be reached/u)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("link", { name: "HTML Model" })).toBeInTheDocument();
  expect(screen.queryByText(/The service cannot be reached/u)).toBeNull();
});
