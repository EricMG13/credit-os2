import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { safeArtifactHref } from "./artifactList";
import { ArtifactDownloads } from "./ArtifactDownloads";

const LOADING = "Loading the model and calculation files…";
const NOT_LISTED = "The original model and calculation files could not be listed.";

function reply(body: unknown, status = 200) {
  return () => Promise.resolve(new Response(JSON.stringify(body), { status }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("says the files are loading, as a status, until the listing answers", async () => {
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal(
    "fetch",
    () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  );
  render(<ArtifactDownloads folder="run" />);
  expect(screen.getByRole("status")).toHaveTextContent(LOADING);
  answer(
    new Response(JSON.stringify({ files: [{ label: "HTML Model", href: "/files/model.html" }] })),
  );
  expect(await screen.findByRole("link", { name: "HTML Model" })).toBeInTheDocument();
  expect(screen.queryByText(LOADING)).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
});

it.each([
  ["an empty object", {}],
  ["a null files value", { files: null }],
  ["a files value that is not a list", { files: "none" }],
  ["a bare list", []],
])(
  "says the files could not be listed when the reply is %s, not a files array",
  async (_name, body) => {
    vi.stubGlobal("fetch", reply(body));
    render(<ArtifactDownloads folder="run" />);
    expect(await screen.findByText(NOT_LISTED)).toBeInTheDocument();
    expect(screen.queryByText(LOADING)).toBeNull();
    expect(screen.getAllByRole("status")).toHaveLength(1);
  },
);

it("says the files could not be listed when the service answers an error", async () => {
  vi.stubGlobal("fetch", reply({ error: "failed" }, 500));
  render(<ArtifactDownloads folder="run" />);
  expect(await screen.findByText(NOT_LISTED)).toBeInTheDocument();
  expect(screen.queryByText(LOADING)).toBeNull();
});

it("keeps the two unavailable notes for an empty listing, with no loading line", async () => {
  vi.stubGlobal("fetch", reply({ files: [] }));
  render(<ArtifactDownloads folder="run" />);
  expect(
    await screen.findByText("The original calculation files are unavailable for this run."),
  ).toBeInTheDocument();
  expect(
    screen.getByText("The original HTML Model is unavailable for this run."),
  ).toBeInTheDocument();
  expect(screen.queryByText(LOADING)).toBeNull();
  expect(screen.queryByText(NOT_LISTED)).toBeNull();
});

it("rejects unsafe artifact hrefs and omits them from download links", async () => {
  expect(safeArtifactHref("/connected/artifacts/run-1/model.html")).toBe(
    "/connected/artifacts/run-1/model.html",
  );
  for (const unsafe of [
    "javascript:alert(1)",
    "https://example.com/model.html",
    "//evil.example/model.html",
    "/connected/artifacts/../secret.json",
    "/connected/artifacts/%2e%2e/secret.json",
    "/connected/artifacts/run-1/a%2Fb.md",
    "/connected/artifacts/run-1/model.html?token=1",
    "/connected/artifacts/run-1/model.html#frag",
    "/connected/artifacts/run-1/bad\nname.md",
    "/\\evil.example/model.html",
  ]) {
    expect(safeArtifactHref(unsafe)).toBeNull();
  }

  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  try {
    vi.stubGlobal(
      "fetch",
      reply({
        files: [
          { label: "Evil JS", href: "javascript:alert(1)" },
          { label: "Evil Origin", href: "https://example.com/x" },
          { label: "Traversal", href: "/connected/artifacts/%2e%2e/secret.json" },
          { label: "HTML Model", href: "/connected/artifacts/unsafe-mix/model.html" },
        ],
      }),
    );
    render(<ArtifactDownloads folder="unsafe-mix" />);
    expect(await screen.findByRole("link", { name: "HTML Model" })).toHaveAttribute(
      "href",
      "/connected/artifacts/unsafe-mix/model.html",
    );
    expect(screen.queryByRole("link", { name: /Evil|Traversal/ })).toBeNull();
    expect(warn).toHaveBeenCalled();
  } finally {
    warn.mockRestore();
  }
});

it("says the files could not be listed and warns when every listed href is unsafe", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  try {
    vi.stubGlobal(
      "fetch",
      reply({
        files: [{ label: "Evil Origin", href: "https://example.com/x" }],
      }),
    );
    render(<ArtifactDownloads folder="unsafe-only" />);
    expect(await screen.findByText(NOT_LISTED)).toBeInTheDocument();
    expect(
      screen.queryByText("The original calculation files are unavailable for this run."),
    ).toBeNull();
    expect(screen.queryAllByRole("link")).toHaveLength(0);
    expect(warn).toHaveBeenCalled();
  } finally {
    warn.mockRestore();
  }
});
