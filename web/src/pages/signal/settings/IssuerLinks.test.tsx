// R17-33 to R17-35: one issuers list. Each Signal issuer's row carries its Library issuer (name,
// pathway, date; never a key), how the link was made, and Link or Unlink; the list reads
// /connected/signal-links again after any issuer write. Texts and bodies are written by hand.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SignalActionsContext } from "../actions";
import type { SignalSettingsIssuer } from "../slice";
import { IssuersSection } from "./IssuersSection";

const issuer = (id: string, name: string, libraryKey: string | null) =>
  ({
    id,
    name,
    aliases: [],
    cik: null,
    libraryKey,
    source: null,
    aiMatch: null,
  }) satisfies SignalSettingsIssuer;

const ISSUERS = [
  issuer("1", "Alpha Holdings", null),
  issuer("2", "Beta plc", "id:beta"),
  issuer("3", "Gamma Corp", null),
];

const REPLY = {
  linked: [
    { id: 1, name: "Alpha Holdings", libraryKey: "id:alpha", how: "automatic" },
    { id: 2, name: "Beta plc", libraryKey: "id:beta", how: "explicit" },
  ],
  via: { "1": "CIK", "2": "explicit" },
  unmatched: [
    {
      id: 3,
      name: "Gamma Corp",
      aliases: [],
      cik: null,
      why: "Two Library issuers have this name.",
    },
  ],
  library: [
    {
      key: "id:alpha",
      name: "Alpha Holdings plc",
      pathway: "deep_credit_assessment",
      asOf: "2024-09-30",
    },
    { key: "id:beta", name: "Beta plc", pathway: "credit_snapshot", asOf: "2026-11-01" },
    { key: "id:gamma", name: "Gamma Corporation", pathway: "custom", asOf: "2026-10-01" },
    { key: "id:gamma-2", name: "Gamma Corporation", pathway: "deep_credit_assessment" },
  ],
};

type Call = { method: string; path: string; body: unknown };

function serve(replies: (init: RequestInit | undefined) => Response) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      calls.push({
        method: init?.method ?? "GET",
        path,
        body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : null,
      });
      return Promise.resolve(replies(init));
    }),
  );
  return calls;
}

function draw(issuers: SignalSettingsIssuer[] = ISSUERS) {
  const write = vi.fn(() =>
    Promise.resolve<{ refusal: string | null; reply: unknown }>({ refusal: null, reply: {} }),
  );
  const refresh = vi.fn();
  render(
    <SignalActionsContext.Provider value={{ write, reveal: vi.fn(), refresh }}>
      <IssuersSection issuers={issuers} filings={null} admin />
    </SignalActionsContext.Provider>,
  );
  return { write, refresh };
}

const row = (name: string) => {
  const found = screen.getByText(name, { selector: "b" }).closest("li");
  if (found === null) throw new Error(`no row for ${name}`);
  return within(found);
};
const reads = (calls: Call[]) => calls.filter((one) => one.method === "GET").length;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the issuers list with its Library links", () => {
  it("shows each row's Library issuer, never its key, and how it was matched", async () => {
    serve(() => Response.json(REPLY));
    draw();
    await screen.findByText("Library: not linked");
    expect(row("Alpha Holdings").getByText(/^Library:/)).toHaveTextContent(
      "Library: Alpha Holdings plc · Deep credit assessment · 30 Sep 2024",
    );
    expect(row("Alpha Holdings").getByText("Matched by SEC number")).toBeVisible();
    expect(row("Beta plc").getByText("Linked by an Admin")).toBeVisible();
    expect(row("Gamma Corp").getByText("Two Library issuers have this name.")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/id:alpha|id:beta|Library key/);
    expect(document.body.textContent).not.toContain("deep_credit_assessment");
  });

  it("offers Library issuers by name, pathway and date, with no raw key or pathway id", async () => {
    serve(() => Response.json(REPLY));
    draw();
    fireEvent.click(await screen.findByRole("button", { name: /Library issuer for Gamma Corp/ }));
    const labels = screen.getAllByRole("option").map((option) => option.textContent);
    expect(labels).toEqual([
      "Alpha Holdings plc · Deep credit assessment · 30 Sep 2024",
      "Beta plc · Full credit assessment · 1 Nov 2026",
      "Gamma Corporation · Custom selection · 1 Oct 2026",
      "Gamma Corporation · Deep credit assessment",
    ]);
  });

  it("links the chosen Library issuer, then draws the service's answer and reads the page again", async () => {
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
    const { refresh } = draw();
    const link = await screen.findByRole("button", { name: "Link: Gamma Corp" });
    expect(link).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: /Library issuer for Gamma Corp/ }));
    fireEvent.click(
      await screen.findByRole("option", { name: /^Gamma Corporation · Custom selection/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Link: Gamma Corp" }));
    await waitFor(() => {
      expect(posted).toBe(true);
    });
    expect(calls.at(-1)).toEqual({
      method: "POST",
      path: "/connected/signal-links",
      body: { issuer: 3, libraryKey: "id:gamma" },
    });
    expect(await screen.findByRole("button", { name: "Unlink: Gamma Corp" })).toBeVisible();
    expect(row("Gamma Corp").getByText(/^Library:/)).toHaveTextContent(
      "Library: Gamma Corporation · Custom selection · 1 Oct 2026",
    );
    await waitFor(() => {
      expect(refresh).toHaveBeenCalledTimes(1);
    });
  });

  it("unlinks with libraryKey null, and says a refusal in the service's sentence", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const calls = serve((init) =>
      init?.method === "POST"
        ? Response.json({ error: "This issuer has no link to remove." }, { status: 409 })
        : Response.json(REPLY),
    );
    const { refresh } = draw();
    fireEvent.click(await screen.findByRole("button", { name: "Unlink: Alpha Holdings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This issuer has no link to remove.",
    );
    expect(calls.at(-1)).toEqual({
      method: "POST",
      path: "/connected/signal-links",
      body: { issuer: 1, libraryKey: null },
    });
    expect(warn).toHaveBeenCalled();
    expect(refresh).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Unlink: Beta plc" })).toBeVisible();
  });

  it("reads the links again after an issuer write the service accepted, and not after a refusal", async () => {
    const calls = serve(() => Response.json(REPLY));
    const { write } = draw();
    await screen.findByText("Library: not linked");
    expect(reads(calls)).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save issuer" }));
    await waitFor(() => {
      expect(reads(calls)).toBe(2);
    });
    write.mockResolvedValueOnce({ refusal: "That name is taken.", reply: {} });
    fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save issuer" }));
    await screen.findByText("That name is taken.");
    expect(reads(calls)).toBe(2);
  });

  it("has no Library key field in New issuer or Edit issuer, and posts none", async () => {
    serve(() => Response.json(REPLY));
    const { write } = draw();
    await screen.findByText("Library: not linked");
    fireEvent.click(screen.getByRole("button", { name: "New issuer" }));
    await screen.findByRole("dialog");
    expect(screen.queryByRole("textbox", { name: /Library/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    fireEvent.click(screen.getByRole("button", { name: "Edit: Beta plc" }));
    await screen.findByRole("dialog");
    expect(screen.queryByRole("textbox", { name: /Library/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save issuer" }));
    await waitFor(() => {
      expect(write).toHaveBeenCalledTimes(1);
    });
    expect(write.mock.calls).toEqual([
      [
        {
          method: "POST",
          path: "/issuers/2/edit",
          body: { name: "Beta plc", aliases: [], cik: null },
        },
      ],
    ]);
  });

  it("says an empty store has no Signal issuers, and says an Admin's unlink is why a row is not linked", async () => {
    serve(() => Response.json({ ...REPLY, linked: [], unmatched: [], via: {} }));
    draw([]);
    expect(await screen.findByText("No Signal issuers yet")).toBeVisible();
    cleanup();
    serve(() =>
      Response.json({
        ...REPLY,
        linked: [],
        via: {},
        unmatched: [
          { id: 3, name: "Gamma Corp", aliases: [], cik: null, why: "An Admin unlinked it." },
        ],
      }),
    );
    draw([issuer("3", "Gamma Corp", "(not linked)")]);
    expect(await screen.findByText("An Admin unlinked it.")).toBeVisible();
    expect(document.body.textContent).not.toContain("(not linked)");
  });
});
