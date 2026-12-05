import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Coverage } from "./Coverage";

const BODY = {
  columns: [],
  issuers: [{ key: "k", name: "Issuer K", sector: "Chemicals", runs: [] }],
  fields: [],
  facts: [],
};

function serve(screens: () => Response, save?: () => Response) {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string, init?: RequestInit) => {
      if (!address.includes("/connected/screens"))
        return Promise.resolve(new Response(JSON.stringify(BODY), { status: 200 }));
      return Promise.resolve(init?.method === "POST" && save ? save() : screens());
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

/** The kit Button in a link colour wraps its label in a data-text span; a bare button does not. */
function expectLinkButton(button: HTMLElement) {
  expect(button.querySelector("[data-text]")).not.toBeNull();
  expect(button.className).toContain("underline");
}

it("E-CV-04: Try again on a failed saved-screens read is a link-styled Button, and the failure is in the error colour", async () => {
  serve(() => new Response("{}", { status: 500 }));
  render(<Coverage />);
  const failure = await screen.findByText("Saved screens could not be loaded.");
  expect(failure.className).toContain("text-error-text");
  expectLinkButton(screen.getByRole("button", { name: "Try again" }));
});

it("E-CV-04: No saved screens keeps the quiet colour", async () => {
  serve(() => new Response(JSON.stringify({ screens: [] }), { status: 200 }));
  render(<Coverage />);
  const empty = await screen.findByText("No saved screens");
  expect(empty.className).not.toContain("text-error-text");
});

it("E-CV-04: the save-failed alert is in the error colour", async () => {
  serve(
    () => new Response(JSON.stringify({ screens: [] }), { status: 200 }),
    () => new Response("{}", { status: 500 }),
  );
  render(<Coverage />);
  await screen.findByText("No saved screens");
  fireEvent.change(screen.getByLabelText("Name for this screen"), { target: { value: "X" } });
  fireEvent.click(screen.getByRole("button", { name: "Save screen" }));
  const alert = await screen.findByRole("alert");
  expect(alert.className).toContain("text-error-text");
  expect(alert.className).not.toContain("text-gap-text");
});

it("E-CV-14: Dismiss on the unknown-issuer notice is a link-styled Button apart from the sentence", async () => {
  serve(() => new Response("{}", { status: 404 }));
  window.history.replaceState(null, "", "/coverage?issuer=nobody");
  render(<Coverage />);
  const dismiss = await screen.findByRole("button", { name: "Dismiss" });
  expectLinkButton(dismiss);
  expect(dismiss.className).toMatch(/\bml-\d|\bmx-\d/);
  fireEvent.click(dismiss);
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
  });
});

it("E-CV-05: a service sentence equal to the title is not shown again as the description", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify({ error: "coverage could not be loaded" }), { status: 500 }),
      ),
    ),
  );
  render(<Coverage />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent.match(/could not be loaded/gi)).toHaveLength(1);
});
