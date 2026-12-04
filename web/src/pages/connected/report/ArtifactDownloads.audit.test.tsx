import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ArtifactDownloads } from "./ArtifactDownloads";

afterEach(() => vi.unstubAllGlobals());

const HASH = `${"ab12".repeat(15)}cdef`;

it("shows the first 12 hex characters of a published hash, the full 64 by title, and states absence only without one", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(
        JSON.stringify({
          files: [
            { label: "HTML Model", href: "/model.html", sha256: HASH },
            { label: "Calculation JSON", href: "/calculation.json" },
          ],
        }),
      ),
    ),
  );
  render(<ArtifactDownloads folder="case" />);
  const model = (await screen.findByRole("link", { name: "HTML Model" })).closest("li");
  const shown = within(model as HTMLElement).getByText(HASH.slice(0, 12));
  expect(shown).toHaveAttribute("title", HASH);
  expect(within(model as HTMLElement).queryByText("No hash published")).toBeNull();
  const calc = screen.getByRole("link", { name: "Calculation JSON" }).closest("li");
  expect(within(calc as HTMLElement).getByText("No hash published")).toBeVisible();
});

function renderOneFile() {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(
        JSON.stringify({ files: [{ label: "HTML Model", href: "/model.html", sha256: HASH }] }),
      ),
    ),
  );
  render(<ArtifactDownloads folder="case" />);
}

it("copies the full 64-character hash from a named control", async () => {
  const writeText = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  renderOneFile();
  fireEvent.click(await screen.findByRole("button", { name: "Copy SHA-256 for HTML Model" }));
  await waitFor(() => {
    expect(writeText).toHaveBeenCalledWith(HASH);
  });
  expect(HASH).toHaveLength(64);
});

it("confirms a copy with Copied in a polite live region for about two seconds, and says when it fails", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    renderOneFile();
    const button = await screen.findByRole("button", { name: "Copy SHA-256 for HTML Model" });
    expect(button).toHaveTextContent("Copy");
    fireEvent.click(button);
    const copied = await screen.findByText("Copied");
    expect(copied.closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
    await act(() => vi.advanceTimersByTimeAsync(1900));
    expect(screen.getByText("Copied")).toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(screen.queryByText("Copied")).toBeNull();
    // The status keeps its width when empty, so the hash and the button do not move (layout is
    // measured in the browser screenshots; jsdom has none).
    expect(copied.closest("[aria-live]")).toHaveClass("min-w-[11ch]");

    writeText.mockImplementationOnce(() => Promise.reject(new Error("denied")));
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    fireEvent.click(button);
    expect(await screen.findByText("Copy failed")).toBeVisible();
  } finally {
    vi.useRealTimers();
  }
});
