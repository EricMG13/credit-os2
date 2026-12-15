/**
 * S3.1 answer key (SPEC-targets.md): E-ST-02, E-ST-03, E-ST-04, E-ST-13, E-ST-15. Each test reads
 * the page where the audit saw the fault and asserts the SPEC Target text.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { setUpConnectedPage, standingApart } from "./connectedTesting";

setUpConnectedPage();

const caps = { credit_snapshot: "30", lite_credit_assessment: "20", deep_credit_assessment: "50" };
const file = new File(["sample input"], "filing.txt", { type: "text/plain" });
const context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
  submission_caps_usd: caps,
};

type Served = Record<string, () => Response | Promise<Response>>;

function serve(extra: Served = {}) {
  const calls: string[] = [];
  const entries: Served = {
    "/connected/context": () => Response.json(context),
    "/api/submissions": () => Response.json({ id: "sub-1" }),
    "/api/submissions/sub-1/files?name=filing.txt": () => Response.json({ name: file.name }),
    "/api/submissions/sub-1/reading": () =>
      Response.json({
        documents: [{ source: file.name, kind: "annual_report", period_end: "2026-06-30" }],
        ignored: [],
        error: "",
      }),
    ...extra,
  };
  const fetchMock = vi.fn((path: string) => {
    calls.push(path);
    const answer = entries[path];
    if (answer) return Promise.resolve(answer());
    if (path.startsWith("/api/issuers/"))
      return Promise.resolve(Response.json({ latest_run: "", runs: 0, latest_as_of: "" }));
    throw new Error(`Unexpected request ${path}`);
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return calls;
}

async function toContext(pathway: string | null = "Deep credit assessment", name = true) {
  fireEvent.change(await screen.findByLabelText("Issuer name", {}, { timeout: 5000 }), {
    target: { value: "Northbridge" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  if (name) fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  if (pathway) fireEvent.click(screen.getByRole("radio", { name: pathway }));
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
}

const ADMIN = "An Admin must set your analyst name before you can review a run.";
const LOCAL =
  'No analyst name is set for this device. Restart the service with --local-user "First Last" to prepare runs.';
/** The sentence is split by its flag's code tag: match the slot by its whole text. */
const slotText = (text: string) => (_: string, node: Element | null) =>
  node?.getAttribute("data-field") === "submitted_by" && node.textContent === text;

function signedIn(local: boolean) {
  return serve({
    "/connected/context": () =>
      Response.json({ ...context, run_access: { can_prepare: true, analyst_name: null } }),
    "/auth/me": () =>
      Response.json({
        account: {
          id: 1,
          display_name: "Casey R",
          profile_type: "analyst",
          ...(local ? { local: true } : {}),
        },
      }),
  });
}

describe("E-ST-03: a signed-in analyst with no analyst name", () => {
  it("shows the Admin sentence in the slot, announced, and refuses Review run with it and focus", async () => {
    const calls = signedIn(false);
    render(<ConnectedApp path="/start" mode="live" signIn />);
    const slot = await screen.findByText(ADMIN, {}, { timeout: 5000 });
    expect(slot).toBeVisible();
    expect(slot.closest("[role='alert'],[aria-live]")).not.toBeNull();
    expect(screen.queryByText("an Admin must set your analyst name")).toBeNull();
    await toContext(null, false);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("heading", { name: "Documents" });
    expect(await screen.findByRole("button", { name: new RegExp(ADMIN) })).toBeVisible();
    await waitFor(() => {
      expect(screen.getByText(ADMIN)).toHaveFocus();
    });
    expect(calls.some((path) => path.endsWith("/summary"))).toBe(false);
  }, 30000);
});

describe("E-ST-04: local work-PC mode with no analyst name", () => {
  it("says how to restart with a first and last name and does not mention an Admin", async () => {
    signedIn(true);
    render(<ConnectedApp path="/start" mode="live" signIn />);
    expect(await screen.findByText(slotText(LOCAL), {}, { timeout: 5000 })).toBeVisible();
    expect(screen.queryByText(/Admin/)).toBeNull();
    await toContext(null, false);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("button", { name: new RegExp("--local-user") })).toBeVisible();
    await waitFor(() => {
      expect(screen.getByText(slotText(LOCAL))).toHaveFocus();
    });
  }, 30000);
});

describe("E-ST-02: Use inputs from latest run", () => {
  it("marks the Issuer ID field for an invalid ID, and for an empty one, one message at a time", async () => {
    serve();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    const id = await screen.findByLabelText("Issuer ID", {}, { timeout: 5000 });
    fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Northbridge" } });
    // A lookup that finds nothing leaves a notice ...
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    expect(await screen.findByText("No earlier run was found for this issuer.")).toBeVisible();
    // ... which goes when the next lookup fails validation on the field.
    fireEvent.change(id, { target: { value: "Bad_ID!" } });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    const invalid = "Enter an issuer ID using letters a–z, digits or hyphens.";
    expect(await screen.findByText(invalid)).toBeVisible();
    expect(id).toHaveAttribute("aria-invalid", "true");
    expect(id).toHaveAccessibleDescription(new RegExp(invalid));
    expect(screen.queryByText("No earlier run was found for this issuer.")).toBeNull();
    fireEvent.change(id, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    const empty = "Enter an issuer ID before looking up its latest run.";
    expect(await screen.findByText(empty)).toBeVisible();
    expect(id).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText(invalid)).toBeNull();
    expect(within(document.body).queryAllByText(empty)).toHaveLength(1);
  });
});

describe("E-ST-13: /start?from= an unknown run", () => {
  it("shows a note on Documents that no earlier run was found and the form is empty", async () => {
    serve({
      "/api/runs/nope/inputs": () => Response.json({ error: "unknown run" }, { status: 404 }),
    });
    render(<ConnectedApp path="/start" search="?from=nope" mode="synthetic" />);
    expect(
      await screen.findByText(
        "No earlier run was found with that ID. The form is empty.",
        {},
        { timeout: 5000 },
      ),
    ).toBeVisible();
    expect(screen.queryByText(/unknown run/)).toBeNull();
    expect(screen.getByLabelText("Issuer name")).toHaveValue("");
  });
});

describe("E-ST-15: research cutoff and Earnings Update periods", () => {
  const sentence = "Research cutoff must be on or before the as-of date (2026-10-31).";

  it("words the review check and the field's own check alike, with the date", async () => {
    serve();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await toContext();
    const cutoff = screen.getByLabelText("Research cutoff");
    fireEvent.change(cutoff, { target: { value: "2026-12-31" } });
    cutoff.dispatchEvent(new Event("invalid", { cancelable: true }));
    await waitFor(() => {
      expect(cutoff).toHaveAccessibleDescription(sentence);
    });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await waitFor(() => {
      expect(cutoff).toHaveAccessibleDescription(sentence);
    });
    expect(cutoff).toHaveAttribute("aria-invalid", "true");
  });

  it("marks both periods at once on an Earnings Update with both blank", async () => {
    serve();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await toContext("Earnings Update");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const current = await screen.findByLabelText(/^Current period/);
    const prior = screen.getByLabelText(/^Prior period/);
    await waitFor(() => {
      expect(current).toHaveAttribute("aria-invalid", "true");
    });
    expect(current).toHaveAccessibleDescription("Current period is required for Earnings Update.");
    expect(prior).toHaveAttribute("aria-invalid", "true");
    expect(prior).toHaveAccessibleDescription("Prior period is required for Earnings Update.");
  });
});

/**
 * A `/auth/me` that stays pending until `release` answers it. Every read made before the release
 * is answered, and a read made after it is answered at once; each read gets its own Response,
 * because a body can be read once. `reads()` counts every read made, before or after the release.
 */
function heldAccountRead() {
  const pending: ((answer: Response) => void)[] = [];
  let body: unknown;
  let answered = false;
  let made = 0;
  return {
    read: () => {
      made += 1;
      return answered
        ? Promise.resolve(Response.json(body))
        : new Promise<Response>((resolve) => {
            pending.push(resolve);
          });
    },
    release: (answer: unknown) => {
      body = answer;
      answered = true;
      for (const resolve of pending.splice(0)) resolve(Response.json(body));
    },
    reads: () => made,
  };
}

describe("E-ST-04: the account read", () => {
  function holdMe(me: () => Promise<Response>) {
    const fetchMock = vi.fn((path: string) => {
      if (path === "/connected/context")
        return Promise.resolve(
          Response.json({ ...context, run_access: { can_prepare: true, analyst_name: null } }),
        );
      if (path === "/auth/me") return me();
      throw new Error(`Unexpected request ${path}`);
    });
    vi.stubGlobal("fetch", standingApart(fetchMock));
  }

  it("draws no analyst-name sentence until /auth/me answers, then the one that applies", async () => {
    const account = heldAccountRead();
    holdMe(account.read);
    render(<ConnectedApp path="/start" mode="live" signIn />);
    // The shell's reads are made as the first render commits; the start page, and so the name
    // slot, mounts only after /connected/context answers. A read made after this is the slot's own.
    const shellReads = account.reads();
    expect(shellReads).toBeGreaterThan(0);
    await screen.findByLabelText("Issuer name", {}, { timeout: 5000 });
    await waitFor(() => {
      expect(account.reads()).toBeGreaterThan(shellReads);
    });
    expect(screen.queryByText(ADMIN)).toBeNull();
    expect(screen.queryByText(slotText(LOCAL))).toBeNull();
    account.release({
      account: { id: 1, display_name: "T", profile_type: "analyst", local: true },
    });
    expect(await screen.findByText(slotText(LOCAL))).toBeVisible();
    expect(screen.queryByText(ADMIN)).toBeNull();
  }, 30000);

  it("focuses the name slot for a Review run pressed before /auth/me answers, then words it for a local session", async () => {
    const account = heldAccountRead();
    serve({
      "/connected/context": () =>
        Response.json({ ...context, run_access: { can_prepare: true, analyst_name: null } }),
      "/auth/me": account.read,
    });
    render(<ConnectedApp path="/start" mode="live" signIn />);
    await toContext(null, false);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("heading", { name: "Documents" });
    await waitFor(() => {
      expect(document.querySelector("[data-field='submitted_by']")).toHaveFocus();
    });
    account.release({
      account: { id: 1, display_name: "T", profile_type: "analyst", local: true },
    });
    expect(await screen.findByRole("button", { name: new RegExp("--local-user") })).toBeVisible();
    expect(screen.queryByText(/Admin/)).toBeNull();
  }, 30000);

  it("logs a non-OK /auth/me and then shows the Admin sentence", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    holdMe(() => Promise.resolve(Response.json({ error: "boom" }, { status: 500 })));
    render(<ConnectedApp path="/start" mode="live" signIn />);
    expect(await screen.findByText(ADMIN, {}, { timeout: 5000 })).toBeVisible();
    expect(
      warn.mock.calls.some(([message]) => String(message).includes("Local work-PC mode")),
    ).toBe(true);
    warn.mockRestore();
  }, 30000);
});
