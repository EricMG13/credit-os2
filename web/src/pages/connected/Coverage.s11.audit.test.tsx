import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Coverage } from "./Coverage";

const BODY = {
  columns: [],
  issuers: [{ key: "a", name: "Issuer A", sector: "Aerospace", runs: [] }],
  fields: [],
  facts: [],
};

type Reply = () => Response;
function serve(coverage: Reply, screens: Reply = () => new Response("{}", { status: 404 })) {
  const fetcher = vi.fn((address: string) =>
    Promise.resolve(address.includes("/connected/screens") ? screens() : coverage()),
  );
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
const ok = () => new Response(JSON.stringify(BODY), { status: 200 });
const json = (status: number, body: unknown) => () =>
  new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

it("E-CV-05: a failed load gives the service's sentence, never the title again, and retry re-requests", async () => {
  let fail = true;
  const fetcher = serve(() => (fail ? json(500, { error: "boom from test" })() : ok()));
  render(<Coverage />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Coverage could not be loaded");
  expect(alert.textContent).toContain("Boom from test.");
  expect(alert.textContent.match(/could not be loaded/g)).toHaveLength(1);
  fail = false;
  const before = fetcher.mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(fetcher.mock.calls.length).toBeGreaterThan(before);
  });
  expect(await screen.findByRole("region", { name: "Screens and filters" })).toBeTruthy();
});

it("E-CV-05: a reply with no error sentence names the status", async () => {
  serve(() => new Response("not json", { status: 503 }));
  render(<Coverage />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("The service could not complete this request (503).");
});

it("E-CV-04: a failed saved-screens read says so, offers Try again and blocks Save with the reason", async () => {
  let fail = true;
  serve(ok, () => (fail ? new Response("{}", { status: 500 }) : json(200, { screens: [] })()));
  render(<Coverage />);
  expect(await screen.findByText("Saved screens could not be loaded.")).toBeTruthy();
  const save = screen.getByRole<HTMLButtonElement>("button", { name: "Save screen" });
  fireEvent.change(screen.getByLabelText("Name for this screen"), { target: { value: "X" } });
  expect(save.disabled).toBe(true);
  expect(screen.getByText("Saved screens must load before a screen can be saved.")).toBeTruthy();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No saved screens")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save screen" }).disabled).toBe(
    false,
  );
});

it("E-CV-14: an issuer key not in the reply opens with a dismissible notice; a known key has none", async () => {
  serve(ok);
  window.history.replaceState(null, "", "/coverage?issuer=bogus");
  render(<Coverage />);
  const notice = await screen.findByText("The issuer in this link is not in Coverage.");
  expect(notice).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByText("The issuer in this link is not in Coverage.")).toBeNull();
  cleanup();
  window.history.replaceState(null, "", "/coverage?issuer=a");
  render(<Coverage />);
  await screen.findByRole("region", { name: "Screens and filters" });
  expect(screen.queryByText("The issuer in this link is not in Coverage.")).toBeNull();
});
