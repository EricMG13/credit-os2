/**
 * The Start run page's Custom selection (PR 7a task 5): offered at the Advanced level only, a picker
 * of whole modules with their reasons and the running sum, hold and cap, three presets, GPT only,
 * and a summary whose server estimate replaces the page's own. The figures are the answer key's
 * (.superpowers/sdd/pr-7a-custom-routing/answer-key-caps.md), copied here as literals.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";
import type { PriorInputs } from "../api";
import { ConnectedApp } from "../ConnectedApp";
import { carriedModules } from "../StartRun";
import { CustomPicker } from "./CustomPicker";
import {
  golden,
  issuerReads,
  recorded,
  setUpConnectedPage,
  standingApart,
  toContext,
  toPurpose,
  type Recorded,
} from "./connectedTesting";
import { chooseControl } from "./testControls";
import { DOCUMENTS, FILES, FILING } from "./goldenFixtures";
import { CUSTOM_TEMPLATE, customSummary } from "./customFixtures";

setUpConnectedPage();

/** What a test makes the service answer Submit with; the usual run is answered when unset. */
let submitAnswer: (() => Response) | undefined;
afterEach(() => {
  submitAnswer = undefined;
});

type Reply = (body: { answers?: { modules?: string[] } }) => Record<string, unknown>;

/** The service as it answers a custom run: `summary` builds the reply to each summary request. */
function service(summary: Reply = () => customSummary(PORTFOLIO_FIT_MODULES)) {
  const log: Recorded[] = [];
  const stored = new Set<string>();
  const fetchMock = vi.fn((input: string, init?: RequestInit) => {
    log.push(recorded(input, init, FILES));
    const url = new URL(input, "http://service.test");
    const name = url.searchParams.get("name") ?? "";
    const reply = (value: unknown, status = 200) =>
      Promise.resolve(Response.json(value, { status }));
    if (input === "/connected/context") return reply(CUSTOM_TEMPLATE);
    if (input === "/api/submissions") return reply({ id: "sub-1" });
    if (url.pathname === "/api/submissions/sub-1/files") {
      stored.add(name);
      return reply({ name });
    }
    if (input === "/api/submissions/sub-1/reading")
      return reply({
        documents: DOCUMENTS.filter(({ source }) => stored.has(source)),
        ignored: [],
        error: "",
      });
    if (input === "/api/submissions/sub-1/summary")
      return reply(
        summary(
          JSON.parse(typeof init?.body === "string" ? init.body : "{}") as {
            answers?: { modules?: string[] };
          },
        ),
      );
    if (input === "/api/submissions/sub-1/submit")
      return submitAnswer
        ? Promise.resolve(submitAnswer())
        : reply({ run: "20261126-120000-01", status: "queued" });
    if (url.pathname.startsWith("/api/issuers/"))
      return reply({ latest_run: "", runs: 0, latest_as_of: "" });
    return reply({ error: `unknown path ${input}` }, 404);
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return log;
}

const PORTFOLIO_FIT_MODULES = ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-3", "CP-5", "CP-6"];

/** Opens the page at Documents with one file read, on the Purpose step. */
async function atPurpose(summary?: Reply, mode: "synthetic" | "live" = "live") {
  const log = service(summary);
  render(<ConnectedApp path="/start" mode={mode} navigate={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText("Issuer name", {}, { timeout: 10000 }), {
    target: { value: "Northbridge Synthetic Group" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2025-03-31" } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  await waitFor(() => {
    expect(issuerReads(log)).toBeGreaterThan(0);
  });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [FILING] } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
  await screen.findByText(/documents? inspected, 0 ignored\./);
  await toPurpose();
  return log;
}

const customCard = () => screen.queryByRole("radio", { name: "Custom selection" });

/** The Custom selection chosen at the Advanced level, and the More context step opened. */
async function atPicker(summary?: Reply) {
  const log = await atPurpose(summary);
  chooseControl("Run form level", "advanced");
  fireEvent.click(screen.getByRole("radio", { name: "Custom selection" }));
  await toContext();
  return log;
}

const picker = () => screen.getByRole("group", { name: "Modules for this run" });
const box = (name: string) => within(picker()).getByRole("checkbox", { name });

describe("the Custom selection option", () => {
  it("is offered at the Advanced level only, with the report's question", async () => {
    await atPurpose();
    expect(customCard()).not.toBeInTheDocument();
    chooseControl("Run form level", "advanced");
    const card = screen.getByRole("radio", { name: "Custom selection" });
    expect(card).not.toBeChecked();
    expect(
      within(screen.getByRole("radiogroup", { name: "Pathway" })).getByText(
        "What do the modules you chose find about this issuer?",
      ),
    ).toBeInTheDocument();
    chooseControl("Run form level", "basic");
    expect(customCard()).not.toBeInTheDocument();
  });

  it("falls back to the default pathway when the level leaves Advanced", async () => {
    await atPurpose();
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("radio", { name: "Custom selection" }));
    expect(screen.getByRole("radio", { name: "Custom selection" })).toBeChecked();
    chooseControl("Run form level", "basic");
    expect(screen.getByRole("radio", { name: "Full credit assessment" })).toBeChecked();
    expect(
      screen
        .getByText(/Custom selection is offered at the Advanced level/)
        .closest('[role="status"]'),
    ).not.toBeNull();
  });

  it("leaves a preset's page as it was: Advanced adds no card to it and no picker", async () => {
    await atPurpose();
    chooseControl("Run form level", "advanced");
    fireEvent.click(screen.getByRole("radio", { name: "Deep credit assessment" }));
    await toContext();
    fireEvent.click(screen.getByRole("button", { name: /^Model and modules\b/u, expanded: false }));
    expect(screen.getByRole("group", { name: "Requested modules" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Modules for this run" })).not.toBeInTheDocument();
  });
});

describe("the picker's design", () => {
  it("hides estimate figures, meters and caps while keeping two columns", async () => {
    await atPicker();
    fireEvent.click(box("Legal & covenants"));
    expect(screen.queryByRole("region", { name: "Estimated from earlier runs" })).toBeNull();
    expect(picker().textContent).not.toMatch(/USD/);
    const list = within(picker()).getAllByRole("list")[0] as HTMLElement;
    expect(list).toHaveClass("lg:grid-cols-2");
  });

  it("describes each checkbox by its purpose, needs and reason", async () => {
    await atPicker();
    fireEvent.click(box("Committee decision"));
    expect(box("Evidence validation")).toHaveAccessibleDescription(
      /Validates the evidence trace.*Needs first.*Added: Needed by Committee decision\./,
    );
    expect(box("Source readiness")).toHaveAccessibleDescription(/Always in: Every run needs/);
    // The attributes name no module: an id or a reference built from a code would.
    for (const node of picker().querySelectorAll("[id], [aria-describedby]"))
      expect(`${node.id} ${node.getAttribute("aria-describedby") ?? ""}`).not.toMatch(
        /CP-[0-9A-Z]/,
      );
  });

  it("hides the custom card cap text", async () => {
    await atPurpose();
    chooseControl("Run form level", "advanced");
    const label = screen.getByRole("radio", { name: "Custom selection" }).closest("label");
    expect(label?.textContent).not.toMatch(/USD|Cap/i);
  });
});

describe("the picker", () => {
  it("lists every offered module by reader name with what it answers and needs", async () => {
    await atPicker();
    expect(screen.queryByRole("group", { name: "Requested modules" })).not.toBeInTheDocument();
    expect(within(picker()).getAllByRole("checkbox")).toHaveLength(21);
    const text = picker().textContent;
    expect(text).not.toMatch(/CP-|USD/);
    expect(text).not.toMatch(/page only/i);
    const row = box("Committee decision").closest("li");
    expect(row).toHaveTextContent("Runs the investment-committee debate and challenge");
    expect(row).toHaveTextContent(
      "Needs first: Source readiness, Financial foundation, Fundamental credit, Security selection and Evidence validation",
    );
    expect(box("Source readiness").closest("li")).toHaveTextContent("Needs nothing first");
    expect(box("Source readiness").closest("li")).toHaveTextContent("No report section of its own");
    expect(box("Committee decision").closest("li")).not.toHaveTextContent(
      "No report section of its own",
    );
    expect(within(picker()).queryByText("Cash flow model")).not.toBeInTheDocument();
    expect(within(picker()).queryByText("Changes since the last run")).not.toBeInTheDocument();
  });

  it("holds Source readiness and Financial foundation in, with the reason", async () => {
    await atPicker();
    for (const name of ["Source readiness", "Financial foundation"]) {
      expect(box(name)).toBeChecked();
      expect(box(name)).toBeDisabled();
      expect(box(name).closest("li")).toHaveTextContent(
        "Every run needs the source register and the financial base.",
      );
    }
  });

  it(
    "ticks a module, adds what it needs with the reason, and takes them away again",
    { timeout: 10_000 },
    async () => {
      await atPicker();
      fireEvent.click(box("Committee decision"));
      for (const name of [
        "Business & governance",
        "Fundamental credit",
        "Security selection",
        "Evidence validation",
      ]) {
        expect(box(name)).toBeChecked();
        expect(box(name)).toBeDisabled();
      }
      expect(box("Evidence validation").closest("li")).toHaveTextContent(
        "Added: Needed by Committee decision.",
      );
      expect(box("Committee decision").closest("li")).not.toHaveTextContent("Added:");
      fireEvent.click(box("Committee decision"));
      expect(box("Fundamental credit")).not.toBeChecked();
      expect(box("Fundamental credit")).toBeEnabled();
    },
  );

  it("starts from one of three presets, which the rules then complete", async () => {
    await atPicker();
    const presets = within(screen.getByRole("group", { name: "Start from" }));
    expect(presets.getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Governance and ESG",
      "Covenant Capacity",
      "Portfolio Fit",
    ]);
    fireEvent.click(presets.getByRole("button", { name: "Governance and ESG" }));
    expect(box("Business & governance")).toBeChecked();
    expect(box("Rates, FX & hedging")).toBeChecked();
    expect(box("Fundamental credit")).not.toBeChecked();
    fireEvent.click(presets.getByRole("button", { name: "Portfolio Fit" }));
    expect(box("Rates, FX & hedging")).not.toBeChecked();
    for (const name of ["Committee decision", "Security selection", "Evidence validation"])
      expect(box(name)).toBeChecked();
    expect(box("Evidence validation").closest("li")).toHaveTextContent(
      "No report section of its own",
    );
  });

  it("offers readable phase scope and submits the parent with a selected phase", async () => {
    const log = await atPicker();
    fireEvent.click(
      within(screen.getByRole("group", { name: "Start from" })).getByRole("button", {
        name: "Covenant Capacity",
      }),
    );
    const parent = box("Legal & covenants").closest("li") as HTMLElement;
    const phase = within(parent).getByRole("checkbox", { name: "Covenant capacity" });
    expect(phase).toHaveAccessibleDescription(/Measures covenant headroom.*Whole module runs/);
    fireEvent.click(phase);
    expect(phase).toBeChecked();
    expect(phase).toHaveAccessibleDescription(
      /Measures covenant headroom.*Core analysis and selected phases run/,
    );
    expect(parent).toHaveTextContent("Core analysis and selected phases run.");
    expect(picker().textContent).not.toMatch(/CP-[0-9A-Z]/);
    expect(picker()).toHaveTextContent("This runs the whole module.");
    fireEvent.click(phase);
    expect(phase).not.toBeChecked();
    expect(parent).toHaveTextContent("Whole module runs.");
    fireEvent.click(phase);
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "none" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    await screen.findByRole("region", { name: "Limits to decide" });
    const asked = log.find(({ path }) => path.endsWith("/summary"));
    const body = JSON.parse(typeof asked?.body === "string" ? asked.body : "{}") as {
      modules: string[];
    };
    expect(body.modules).toEqual(["CP-4", "CP-4A"]);
  });

  it("keeps phaseAdded across unrelated CP-2E toggles (B05-02)", async () => {
    await atPicker();
    fireEvent.click(
      within(screen.getByRole("group", { name: "Start from" })).getByRole("button", {
        name: "Portfolio Fit",
      }),
    );
    const security = box("Security selection").closest("li") as HTMLElement;
    expect(security).toHaveTextContent("Added: Needed by Committee decision.");
    const phase = within(security).getByRole("checkbox", {
      name: "Instrument priority and recovery",
    });
    fireEvent.click(phase);
    expect(phase).toBeChecked();
    expect(security).not.toHaveTextContent("Added:");
    fireEvent.click(box("Rates, FX & hedging"));
    expect(box("Rates, FX & hedging")).toBeChecked();
    fireEvent.click(phase);
    expect(phase).not.toBeChecked();
    expect(security).toHaveTextContent("Added: Needed by Committee decision.");
    fireEvent.click(box("Committee decision"));
    expect(box("Security selection")).not.toBeChecked();
    expect(box("Security selection")).toBeEnabled();
  });

  it("offers GPT only, and says why", async () => {
    await atPicker();
    const model = screen.getByLabelText("Model");
    expect([...model.querySelectorAll("option")].map((option) => option.textContent)).toEqual([
      "GPT Sol",
    ]);
    expect(screen.getByText("A custom selection is estimated from GPT runs only.")).toBeVisible();
    const efforts = [...screen.getByLabelText("Reasoning effort").querySelectorAll("option")];
    expect(efforts.map((option) => option.getAttribute("value"))).toEqual([
      "fast",
      "balanced",
      "high",
    ]);
  });

  it("is drawn open on the Model and modules section", async () => {
    await atPicker();
    const trigger = screen.getByRole("button", { name: /^Model and modules\b/u, expanded: true });
    expect(document.getElementById(trigger.getAttribute("aria-controls") ?? "")).toContainElement(
      picker(),
    );
  });
});

/** Review run from the picker with Portfolio Fit chosen, then every limit decided and approved. */
async function reviewPortfolioFit() {
  fireEvent.click(
    within(screen.getByRole("group", { name: "Start from" })).getByRole("button", {
      name: "Portfolio Fit",
    }),
  );
  fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "none" } });
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  await screen.findByRole("region", { name: "Limits to decide" });
}

function approve() {
  const limits = screen.getByRole("region", { name: "Limits to decide" });
  for (const check of within(limits).getAllByRole("checkbox")) fireEvent.click(check);
  fireEvent.click(screen.getByRole("checkbox", { name: /^Approve: I have read this summary/ }));
}

describe("the summary and the submit", () => {
  it("sends the chosen list without X-Shown-Cap and hides USD on review", async () => {
    const log = await atPicker();
    await reviewPortfolioFit();
    const asked = log.find(({ path }) => path.endsWith("/summary"));
    expect(asked?.headers).not.toHaveProperty("X-Shown-Cap");
    const body = JSON.parse(typeof asked?.body === "string" ? asked.body : "{}") as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({
      modules: ["CP-6"],
      level: "advanced",
      model: "gpt",
      context: { run: { pathway: "custom" } },
    });
    expect(screen.queryByRole("region", { name: "What it will cost" })).toBeNull();
    approve();
    fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => {
      expect(log.some(({ path }) => path.endsWith("/submit"))).toBe(true);
    });
    const submitted = log.find(({ path }) => path.endsWith("/submit"));
    expect(submitted?.headers).not.toHaveProperty("X-Shown-Cap");
  }, 15_000);

  it("sends the custom list at the Advanced level without X-Shown-Cap", async () => {
    const log = await atPicker();
    await reviewPortfolioFit();
    approve();
    fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await waitFor(() => {
      expect(log.some(({ path }) => path.endsWith("/submit"))).toBe(true);
    });
    await expect(golden(log)).toMatchFileSnapshot("./requests.golden/custom-portfolio-fit.golden");
  });

  it("accepts a custom summary without estimate and hides Leave out and CP- codes", async () => {
    await atPicker(() => customSummary(PORTFOLIO_FIT_MODULES, { cap: undefined }));
    await reviewPortfolioFit();
    expect(screen.getByRole("region", { name: "Review and start" })).not.toHaveTextContent(/USD/);
    expect(document.body.textContent).not.toMatch(/CP-[0-9A-Z]/);
    expect(screen.queryByRole("button", { name: /^Leave out/ })).not.toBeInTheDocument();
  });

  it("says a refusal of the submit in names too, never a module id", async () => {
    const log = await atPicker();
    await reviewPortfolioFit();
    approve();
    submitAnswer = () =>
      Response.json(
        { error: "--modules: CP-L20 is a phase of CP-2, not a whole module; choose CP-2." },
        { status: 400 },
      );
    fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    const notice = await screen.findByText(/Review the run again before submitting/);
    expect(notice.textContent).toContain("Fundamental credit");
    expect(notice.textContent).not.toMatch(/CP-[0-9A-Z]|--modules/);
    expect(log.some(({ path }) => path.endsWith("/submit"))).toBe(true);
  });

  it("says a custom summary's refusal in names, never a module id", async () => {
    await atPicker(() => ({
      error:
        "--modules: CP-L20 is a phase of CP-2, not a whole module; choose CP-2 (CP-5A needs CP-L23).",
    }));
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "none" } });
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent("Fundamental credit");
    expect(notice.textContent).not.toMatch(/CP-[0-9A-Z]|--modules/);
  });
});

describe("an earlier custom run carried into the form", () => {
  const earlier = (modules: string[]): PriorInputs => ({
    issuer_id: "x",
    issuer_name: "X",
    context: {
      schema: "context/1",
      run: { as_of: "", pathway: "custom", case_kind: "public" },
      identity: { issuer_name: "X", issuer_id: "x" },
    },
    files: [],
    level: "advanced",
    modules,
    max_turns: 32,
  });

  it("keeps scoped module phases when an earlier custom run is carried into the form", () => {
    expect(
      carriedModules(earlier(["CP-6", "CP-6A", "CP-MODEL", "CP-1A", "CP-2C", "CP-8"])),
    ).toEqual(["CP-1A", "CP-2C", "CP-6", "CP-6A"]);
    expect(carriedModules(earlier(["CP-6A"]))).toEqual([]);
  });
});

it("U20-03 states the scope of a module once, not under every phase it offers", async () => {
  await atPicker();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Start from" })).getByRole("button", {
      name: "Covenant Capacity",
    }),
  );
  const parent = box("Legal & covenants").closest("li") as HTMLElement;
  for (const phase of ["Covenant capacity", "Structural priority", "Intercreditor control"])
    expect(within(parent).getByRole("checkbox", { name: phase })).toBeInTheDocument();
  const visible = within(parent)
    .getAllByText(/Whole module runs\./u)
    .filter((node) => node.closest(".sr-only") === null);
  expect(visible).toHaveLength(1);
});

it("prunes phaseAdded when modules resets externally (B05-02)", () => {
  function Harness() {
    const [modules, setModules] = useState<string[]>(["CP-6"]);
    return (
      <>
        <button
          type="button"
          onClick={() => {
            setModules([]);
          }}
        >
          External clear
        </button>
        <button
          type="button"
          onClick={() => {
            setModules(["CP-3", "CP-3A"]);
          }}
        >
          External restore
        </button>
        <CustomPicker view={{ modules, chooseModules: setModules }} />
      </>
    );
  }
  render(<Harness />);
  const phaseBox = () => {
    const row = box("Security selection").closest("li") as HTMLElement;
    return within(row).getByRole("checkbox", { name: "Instrument priority and recovery" });
  };
  fireEvent.click(phaseBox());
  fireEvent.click(screen.getByRole("button", { name: "External clear" }));
  fireEvent.click(screen.getByRole("button", { name: "External restore" }));
  fireEvent.click(phaseBox());
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeEnabled();
});

it("clears phaseAdded on single-step external module replacements (B05-02)", () => {
  function Harness() {
    const [modules, setModules] = useState<string[]>(["CP-6"]);
    return (
      <>
        <button
          type="button"
          onClick={() => {
            setModules(["CP-3", "CP-3A"]);
          }}
        >
          Replace with CP-3 and phase
        </button>
        <button
          type="button"
          onClick={() => {
            setModules(["CP-3"]);
          }}
        >
          Replace with CP-3 only
        </button>
        <button
          type="button"
          onClick={() => {
            setModules(["CP-6"]);
          }}
        >
          Reset to CP-6
        </button>
        <CustomPicker view={{ modules, chooseModules: setModules }} />
      </>
    );
  }
  render(<Harness />);
  const phaseBox = () => {
    const row = box("Security selection").closest("li") as HTMLElement;
    return within(row).getByRole("checkbox", { name: "Instrument priority and recovery" });
  };
  fireEvent.click(phaseBox());
  fireEvent.click(screen.getByRole("button", { name: "Replace with CP-3 and phase" }));
  fireEvent.click(phaseBox());
  expect(phaseBox()).not.toBeChecked();
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: "Reset to CP-6" }));
  fireEvent.click(phaseBox());
  fireEvent.click(screen.getByRole("button", { name: "Replace with CP-3 only" }));
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeEnabled();
  fireEvent.click(phaseBox());
  expect(phaseBox()).toBeChecked();
  fireEvent.click(phaseBox());
  expect(phaseBox()).not.toBeChecked();
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeEnabled();
});

it("preserves phaseAdded when chooseModules normalizes module order (B05-02)", () => {
  function Harness() {
    const [modules, setModules] = useState<string[]>(["CP-6"]);
    const chooseModules = (next: string[]) => {
      setModules([...next].sort());
    };
    return <CustomPicker view={{ modules, chooseModules }} />;
  }
  render(<Harness />);
  const phaseBox = () =>
    within(box("Security selection").closest("li") as HTMLElement).getByRole("checkbox", {
      name: "Instrument priority and recovery",
    });
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeDisabled();
  fireEvent.click(phaseBox());
  expect(phaseBox()).toBeChecked();
  expect(box("Security selection")).toBeEnabled();
  fireEvent.click(phaseBox());
  expect(phaseBox()).not.toBeChecked();
  expect(box("Security selection")).toBeChecked();
  expect(box("Security selection")).toBeDisabled();
});
