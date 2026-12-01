import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IssuerLinks } from "./IssuerLinks";

const REPLY = {
  linked: [
    { id: 1, name: "Alpha Holdings", libraryKey: "id:alpha", how: "automatic" },
    { id: 2, name: "Beta plc", libraryKey: "id:beta", how: "explicit" },
  ],
  via: { "1": "CIK", "2": "explicit" },
  unmatched: [{ id: 3, name: "Gamma Corp", aliases: ["GMC"], cik: "0000123456" }],
  library: [
    { key: "id:alpha", name: "Alpha Holdings plc" },
    { key: "id:beta", name: "Beta plc" },
    { key: "id:gamma", name: "Gamma Corporation" },
  ],
};

function serve(replies: (init: RequestInit | undefined) => Response) {
  const calls: { method: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_path: string, init?: RequestInit) => {
      calls.push({
        method: init?.method ?? "GET",
        body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : null,
      });
      return Promise.resolve(replies(init));
    }),
  );
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IssuerLinks", () => {
  it("tells two Library issuers of one name apart by the detail the service sends", async () => {
    serve(() =>
      Response.json({
        ...REPLY,
        library: [
          { key: "id:tdg", name: "TransDigm", detail: "id:tdg, credit_snapshot, as of 2026-11-01" },
          { key: "id:tdg-2", name: "TransDigm", detail: "id:tdg-2, custom, as of 2026-10-01" },
          { key: "id:beta", name: "Beta plc" },
        ],
      }),
    );
    render(<IssuerLinks />);
    const select = await screen.findByRole("combobox", { name: "Library issuer for Gamma Corp" });
    const labels = within(select)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(labels).toEqual([
      "Choose a Library issuer",
      "TransDigm (id:tdg, credit_snapshot, as of 2026-11-01)",
      "TransDigm (id:tdg-2, custom, as of 2026-10-01)",
      "Beta plc",
    ]);
  });

  it("lists unmatched issuers and how each link was made", async () => {
    serve(() => Response.json(REPLY));
    render(<IssuerLinks />);
    const region = await screen.findByRole("region", { name: "Library links" });
    expect(within(region).getByText("Not linked (1)")).toBeVisible();
    expect(within(region).getByText("SEC number 0000123456 · GMC")).toBeVisible();
    const row = (name: string) => within(region).getByText(name, { selector: "b" }).closest("li");
    expect(row("Alpha Holdings")).toHaveTextContent("Alpha Holdings plc · Matched by SEC number");
    expect(row("Beta plc")).toHaveTextContent("Beta plc · Linked by an Admin");
    expect(region.textContent).not.toContain("(not linked)");
  });

  it("links an unmatched issuer to the chosen Library issuer, then shows the service's answer", async () => {
    let posted = false;
    const calls = serve((init) => {
      if (init?.method !== "POST") return Response.json(REPLY);
      posted = true;
      return Response.json({
        ...REPLY,
        unmatched: [],
        linked: [
          ...REPLY.linked,
          { id: 3, name: "Gamma Corp", libraryKey: "id:gamma", how: "explicit" },
        ],
        via: { ...REPLY.via, "3": "explicit" },
      });
    });
    render(<IssuerLinks />);
    const link = await screen.findByRole("button", { name: "Link: Gamma Corp" });
    expect(link).toBeDisabled();
    fireEvent.change(screen.getByRole("combobox", { name: "Library issuer for Gamma Corp" }), {
      target: { value: "id:gamma" },
    });
    fireEvent.click(link);
    await waitFor(() => {
      expect(posted).toBe(true);
    });
    expect(calls.at(-1)).toEqual({ method: "POST", body: { issuer: 3, libraryKey: "id:gamma" } });
    expect(await screen.findByText("Every Signal issuer is linked.")).toBeVisible();
  });

  it("unlinks with libraryKey null, and says a refusal in the service's sentence", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const calls = serve((init) =>
      init?.method === "POST"
        ? Response.json({ error: "This issuer has no link to remove." }, { status: 409 })
        : Response.json(REPLY),
    );
    render(<IssuerLinks />);
    fireEvent.click(await screen.findByRole("button", { name: "Unlink: Alpha Holdings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This issuer has no link to remove.",
    );
    expect(calls.at(-1)).toEqual({ method: "POST", body: { issuer: 1, libraryKey: null } });
    expect(warn).toHaveBeenCalled();
    // The list stays as it was.
    expect(screen.getByRole("button", { name: "Unlink: Beta plc" })).toBeVisible();
  });
});
