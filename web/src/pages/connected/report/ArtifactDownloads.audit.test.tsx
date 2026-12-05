import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

it("copies the full 64-character hash from a named control", async () => {
  const writeText = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(
        JSON.stringify({ files: [{ label: "HTML Model", href: "/model.html", sha256: HASH }] }),
      ),
    ),
  );
  render(<ArtifactDownloads folder="case" />);
  fireEvent.click(await screen.findByRole("button", { name: "Copy SHA-256 for HTML Model" }));
  await waitFor(() => {
    expect(writeText).toHaveBeenCalledWith(HASH);
  });
  expect(HASH).toHaveLength(64);
});
