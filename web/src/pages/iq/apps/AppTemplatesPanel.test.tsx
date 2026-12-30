import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { AppTemplatesPanel } from "./AppTemplatesPanel";
import type { AppTemplatesResponse, StarterTemplate } from "./appsApi";

const heldClauses = ["K3_REAL_DEAL_FIELDS", "K9A_EXECUTED_REPLACEMENT"];
const relativeValue: StarterTemplate = {
  templateId: "tpl-rv-challenge",
  title: "Relative value challenge",
  purpose: "Compare cohort spreads.",
  methodId: "relative-value",
  methodVersion: "MV-1",
  qualificationStatus: "verified",
  heldClauses: [],
};
const newIssue: StarterTemplate = {
  ...relativeValue,
  templateId: "tpl-new-issue-review",
  title: "New issue review",
  purpose: "Review preliminary terms.",
  methodId: "frame-question",
  heldClauses,
};
const earnings: StarterTemplate = {
  ...relativeValue,
  templateId: "tpl-earnings-decision-review",
  title: "Earnings and decision review",
  purpose: "Review earnings for the selected period.",
  methodId: "earnings-refresh",
};
const gallery: AppTemplatesResponse = {
  templates: [relativeValue, newIssue, earnings],
  qualificationExamples: [
    {
      templateId: "ll-2-loan-grid",
      title: "Leveraged loans grid (LL-2)",
      methodId: "ll-2-loan-grid",
      status: "unavailable_held",
      activationAllowed: false,
      heldReason:
        "Pending LL-2 approval, method text, provenance, and integration evidence (V4-K16-14).",
      safeAlternative: {
        templateId: relativeValue.templateId,
        mode: "trial_grid_generic",
        label: "Use generic 3-row trial grid (does not satisfy V4-K16-14)",
      },
    },
  ],
};
const appId = "private-review";
const templatePath = "/app-templates";
const receipt = { appId, version: 1, rev: 1, status: "private", replayed: false };
const refusal = (status: number, error: string) => Response.json({ error }, { status });
type Reply = (path: string, init?: RequestInit) => Response | Promise<Response> | undefined;

function fixture(reply?: Reply) {
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const response = reply?.(path, init);
    if (response) return Promise.resolve(response);
    if (path.endsWith(templatePath)) return Promise.resolve(Response.json(gallery));
    if (path.endsWith("/app-catalogue"))
      return Promise.resolve(Response.json({ capabilities: [], methods: [], blockKinds: [] }));
    if (path.endsWith("/apps")) return Promise.resolve(Response.json({ apps: [] }));
    return Promise.resolve(refusal(404, "unavailable"));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function renderGallery() {
  render(
    <AppTemplatesPanel
      onOpenApp={vi.fn()}
      onOpenSafeAlternative={vi.fn()}
      onBusyChange={vi.fn()}
    />,
  );
}

const button = (name: string) => screen.getByRole("button", { name });
const card = (name: string) => within(screen.getByRole("article", { name }));
const bodyOf = (init?: RequestInit): unknown =>
  typeof init?.body === "string" ? JSON.parse(init.body) : undefined;

async function openTemplates() {
  await screen.findByRole("button", { name: "Templates" });
  fireEvent.click(button("Templates"));
  await screen.findByRole("heading", { name: relativeValue.title });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("loads the three starters and dismisses the onboarding without a request", async () => {
  const fetch = fixture();
  renderGallery();
  expect(screen.getByRole("status")).toHaveTextContent("Loading starter templates");
  const onboarding = within(screen.getByRole("region", { name: "App onboarding" }));
  expect(onboarding.getAllByRole("listitem").map((step) => step.textContent)).toEqual([
    expect.stringContaining("live capability catalogue"),
    expect.stringContaining("zero-model Source Preview or Trial-3"),
    expect.stringContaining("inspect history, or clone privately"),
  ]);
  for (const template of gallery.templates) {
    expect(await screen.findByRole("heading", { name: template.title })).toBeVisible();
    expect(card(template.title).getByText(template.purpose)).toBeVisible();
    expect(card(template.title).getByText(`${template.methodId} · MV-1`)).toBeVisible();
  }
  expect(card(newIssue.title).getByText("Held clauses (K3, 40D K9a)")).toBeVisible();
  expect(card(newIssue.title).getByText(heldClauses.join(", "))).toBeVisible();
  fireEvent.click(button("Dismiss onboarding"));
  expect(screen.queryByRole("region", { name: "App onboarding" })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
  const [path, init] = fetch.mock.calls[0] ?? [];
  expect(path?.split("/")).toEqual(["", "connected", "iq", "app-templates"]);
  expect(init?.method ?? "GET").toBe("GET");
});

it.each([
  [relativeValue, false],
  [newIssue, true],
  [earnings, false],
] as const)(
  "opens %j in Composer as a private app (customized: %s)",
  async (template, customize) => {
    const title = customize ? "Financing decision" : template.title;
    const purpose = "Check the financing terms.";
    const block = { blockId: "ctx", kind: "context_selector", order: 0, capabilityPin: null };
    const later = { ...block, blockId: "dst", kind: "draft_destination", order: 1 };
    const fetch = fixture((path) => {
      if (path.endsWith("/instantiate"))
        return Response.json(
          { app: receipt, templateId: template.templateId, heldClauses: template.heldClauses },
          { status: 201 },
        );
      if (path.endsWith(`/apps/${appId}`))
        return Response.json({
          ...receipt,
          liveStatus: "current",
          definition: { title, blocks: [later, block] },
        });
    });
    render(<AppComposerPanel />);
    await screen.findByRole("form", { name: "App composer" });
    expect(fetch.mock.calls.some(([path]) => path.endsWith(templatePath))).toBe(false);
    await openTemplates();
    const choice = card(template.title);
    if (customize) {
      fireEvent.click(choice.getByRole("button", { name: "Customize & instantiate" }));
      expect(choice.getByLabelText(/^App ID/)).toHaveDisplayValue(
        /^tpl-new-issue-review-[a-f0-9]+$/,
      );
      expect(choice.getByLabelText(/^Title/)).toHaveValue(template.title);
      expect(choice.getByLabelText(/^Purpose/)).toHaveValue(template.purpose);
      fireEvent.change(choice.getByLabelText(/^App ID/), { target: { value: appId } });
      fireEvent.change(choice.getByLabelText(/^Title/), { target: { value: title } });
      fireEvent.change(choice.getByLabelText(/^Purpose/), { target: { value: purpose } });
      fireEvent.click(choice.getByRole("button", { name: "Create private app" }));
    } else fireEvent.click(choice.getByRole("button", { name: "Use defaults" }));
    const composer = within(await screen.findByRole("form", { name: "App composer" }));
    expect(composer.getByLabelText(/^Title/)).toHaveValue(title);
    expect(composer.getByLabelText(/^App ID/)).toHaveValue(appId);
    expect(composer.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      expect.stringMatching(/^context selector/),
      expect.stringMatching(/^draft destination/),
    ]);
    if (customize) expect(composer.getByText(heldClauses.join(", "))).toBeVisible();
    const posts = fetch.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(1);
    const [path, init] = posts[0] ?? [];
    expect(path?.split("/")).toEqual([
      "",
      "connected",
      "iq",
      "app-templates",
      template.templateId,
      "instantiate",
    ]);
    const operationId: unknown = expect.stringMatching(/^[a-f0-9-]{36}$/);
    const generatedId: unknown = expect.stringMatching(
      new RegExp(`^${template.templateId}-[a-f0-9]{16}$`),
    );
    expect(bodyOf(init)).toEqual(
      customize
        ? { appId, title, purpose, operationId }
        : {
            appId: generatedId,
            operationId,
          },
    );
    expect(fetch.mock.calls.filter(([path]) => path.endsWith("/apps"))).toHaveLength(2);
    expect(fetch.mock.calls.filter(([path]) => path.endsWith(`/apps/${appId}`))).toHaveLength(1);
  },
);

it("disables a method awaiting requalification while keeping other starters usable", async () => {
  const drift = { ...relativeValue, qualificationStatus: "unverified_requalification_required" };
  const fetch = fixture((path) =>
    path.endsWith(templatePath)
      ? Response.json({ ...gallery, templates: [drift, newIssue, earnings] })
      : undefined,
  );
  renderGallery();
  expect(await screen.findByText("Requalification required")).toBeVisible();
  for (const name of ["Use defaults", "Customize & instantiate"]) {
    const disabled = card(relativeValue.title).getByRole("button", { name });
    expect(disabled).toBeDisabled();
    fireEvent.click(disabled);
    expect(card(newIssue.title).getByRole("button", { name })).toBeEnabled();
  }
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("keeps LL-2 disabled and opens the generic grid without requests", async () => {
  const fetch = fixture();
  render(<AppComposerPanel />);
  await openTemplates();
  const loan = card("Leveraged loans grid (LL-2)");
  expect(loan.getByText("Held (LL-2 / V4-K16-14)")).toBeVisible();
  expect(loan.getByText(/Pending LL-2 approval/)).toBeVisible();
  const launch = loan.getByRole("button", { name: "Launch Leveraged Loans (LL-2)" });
  expect(launch).toBeDisabled();
  expect(launch).toHaveAttribute("aria-disabled", "true");
  fetch.mockClear();
  fireEvent.click(launch);
  fireEvent.click(loan.getByRole("button", { name: "Safe alternative" }));
  expect(screen.getByRole("region", { name: "Trial-3 document grid" })).toBeVisible();
  const notice = screen.getByText(/does not satisfy V4-K16-14/);
  expect(notice).toHaveAttribute("role", "status");
  expect(notice).toHaveTextContent("LL-2 remains held");
  expect(fetch).not.toHaveBeenCalled();
});

it("fails closed when the starter template list is unavailable", async () => {
  const fetch = fixture(() => refusal(503, "unavailable"));
  renderGallery();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Starter templates could not be loaded",
  );
  expect(screen.queryAllByRole("article")).toHaveLength(0);
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each([
  [409, "template_withdrawn", "has been withdrawn"],
  [409, "app_exists", "app ID is already in use"],
  [422, "no_approved_capability", "requires an approved capability"],
  [422, "method_unverified", "requires requalification"],
  [422, "method_held", "method is held"],
  [503, "unavailable", "Starter templates are currently unavailable"],
] as const)("surfaces HTTP %i %s without opening an app", async (status, code, message) => {
  const fetch = fixture((path) =>
    path.endsWith("/instantiate") ? refusal(status, code) : undefined,
  );
  const onOpenApp = vi.fn();
  render(
    <AppTemplatesPanel
      onOpenApp={onOpenApp}
      onOpenSafeAlternative={vi.fn()}
      onBusyChange={vi.fn()}
    />,
  );
  await screen.findByRole("heading", { name: relativeValue.title });
  fireEvent.click(card(relativeValue.title).getByRole("button", { name: "Use defaults" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(onOpenApp).not.toHaveBeenCalled();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("allows recovery from a read failure after creation without a second write", async () => {
  const fetch = fixture((path) =>
    path.endsWith("/instantiate")
      ? Response.json(
          { app: receipt, templateId: relativeValue.templateId, heldClauses: [] },
          { status: 201 },
        )
      : undefined,
  );
  render(<AppComposerPanel />);
  await openTemplates();
  fireEvent.click(card(relativeValue.title).getByRole("button", { name: "Use defaults" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Reopen it from Saved apps");
  expect(button("Composer")).toHaveAttribute("aria-pressed", "true");
  expect(fetch.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});

it("ignores a completed instantiation after the viewer has changed", async () => {
  let finish: (value: Response) => void = vi.fn();
  const write = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  const fetch = fixture((path) => (path.endsWith("/instantiate") ? write : undefined));
  const { rerender } = render(<AppComposerPanel viewerId={1} />);
  await openTemplates();
  const useDefaults = card(relativeValue.title).getByRole("button", { name: "Use defaults" });
  fireEvent.click(useDefaults);
  fireEvent.click(useDefaults);
  expect(button("Composer")).toBeDisabled();
  expect(fetch.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  rerender(<AppComposerPanel viewerId={2} />);
  await act(async () => {
    finish(Response.json({ app: receipt, templateId: relativeValue.templateId, heldClauses: [] }));
    await write;
  });
  await waitFor(() => expect(button("Composer")).toBeEnabled());
  expect(screen.getByLabelText(/^App ID/)).toHaveValue("");
  expect(fetch.mock.calls.some(([path]) => path.endsWith(`/apps/${appId}`))).toBe(false);
});
