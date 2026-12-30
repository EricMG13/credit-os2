import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { makeDeferred } from "../iqTestHelpers";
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
const newIssue = {
  ...relativeValue,
  templateId: "tpl-new-issue-review",
  title: "New issue review",
  purpose: "Review preliminary terms.",
  methodId: "frame-question",
  heldClauses,
};
const earnings = {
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
const templatePath = "/connected/iq/app-templates";
const appsPath = "/connected/iq/apps";
const appPath = `${appsPath}/${appId}`;
const cataloguePath = "/connected/iq/app-catalogue";
const receipt = { appId, version: 1, rev: 1, status: "private", replayed: false };
const context = { blockId: "ctx", kind: "context_selector", order: 0, capabilityPin: null };
const refusal = (status: number, error: string) => Response.json({ error }, { status });
const created = ({ templateId, heldClauses }: StarterTemplate) =>
  Response.json({ app: receipt, templateId, heldClauses }, { status: 201 });
type Reply = (path: string, init?: RequestInit) => Response | Promise<Response> | undefined;
function fixture(reply?: Reply) {
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const response = reply?.(path, init);
    if (response) return Promise.resolve(response);
    if (path === templatePath) return Promise.resolve(Response.json(gallery));
    if (path === cataloguePath)
      return Promise.resolve(Response.json({ capabilities: [], methods: [], blockKinds: [] }));
    if (path === appsPath) return Promise.resolve(Response.json({ apps: [] }));
    return Promise.resolve(refusal(404, "unavailable"));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
function renderGallery() {
  const onOpenApp = vi.fn();
  const props = { onOpenApp, onOpenSafeAlternative: vi.fn(), onBusyChange: vi.fn() };
  render(<AppTemplatesPanel {...props} />);
  return onOpenApp;
}
const button = (name: string) => screen.getByRole("button", { name });
const card = (name: string) => within(screen.getByRole("article", { name }));
const defaults = () => card(relativeValue.title).getByRole("button", { name: "Use defaults" });
const savedApps = () => screen.getByLabelText("Saved apps");
const writes = (fetch: ReturnType<typeof fixture>) =>
  fetch.mock.calls.filter(([, init]) => init?.method === "POST");
const bodyOf = (init?: RequestInit): unknown =>
  typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
const refocus = () => fireEvent.focus(window);
async function openTemplates() {
  fireEvent.click(await screen.findByRole("button", { name: "Templates" }));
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
  const requests = fetch.mock.calls.map(([path, init]) => [path, init?.method ?? "GET"]);
  expect(requests).toEqual([[templatePath, "GET"]]);
});
it.each(gallery.templates)("opens $title as a private app in Composer", async (template) => {
  const customize = template === newIssue;
  const title = customize ? "Financing decision" : template.title;
  const purpose = "Check the financing terms.";
  const idPattern = new RegExp(`^${template.templateId}-[a-f0-9]{16}$`);
  const kind = customize ? "cited_table" : "draft_destination";
  const methodRef = customize ? { methodId: "frame-question", methodVersion: "MV-1" } : null;
  const later = { ...context, blockId: "dst", order: 1, kind, methodRef };
  const shape = customize ? { subjectType: "instrument", outputType: "evidence_brief" } : {};
  const definition = { title, ...shape, blocks: [later, context] };
  const fetch = fixture((path) => {
    if (path.endsWith("/instantiate")) return created(template);
    if (path === appsPath) return Response.json({ apps: [{ ...receipt, title }] });
    if (path === appPath) return Response.json({ ...receipt, liveStatus: "current", definition });
  });
  render(<AppComposerPanel />);
  await screen.findByRole("form", { name: "App composer" });
  expect(fetch.mock.calls.some(([path]) => path === templatePath)).toBe(false);
  await openTemplates();
  if (customize) {
    const choice = card(template.title);
    fireEvent.click(choice.getByRole("button", { name: "Customize & instantiate" }));
    expect(choice.getByLabelText(/^App ID/)).toHaveDisplayValue(idPattern);
    expect(choice.getByLabelText(/^Title/)).toHaveValue(template.title);
    expect(choice.getByLabelText(/^Purpose/)).toHaveValue(template.purpose);
    fireEvent.change(choice.getByLabelText(/^App ID/), { target: { value: appId } });
    fireEvent.change(choice.getByLabelText(/^Title/), { target: { value: title } });
    fireEvent.change(choice.getByLabelText(/^Purpose/), { target: { value: purpose } });
    fireEvent.click(choice.getByRole("button", { name: "Create private app" }));
  } else fireEvent.click(card(template.title).getByRole("button", { name: "Use defaults" }));
  const composer = within(await screen.findByRole("form", { name: "App composer" }));
  expect(composer.getByLabelText(/^Title/)).toHaveValue(title);
  expect(composer.getByLabelText(/^App ID/)).toHaveValue(appId);
  expect(composer.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    expect.stringMatching(/^context selector/),
    expect.stringMatching(customize ? /^cited table/ : /^draft destination/),
  ]);
  expect(writes(fetch)).toHaveLength(1);
  const [path, init] = writes(fetch)[0] ?? [];
  const operationId: unknown = expect.stringMatching(/^[a-f0-9-]{36}$/);
  const generatedId: unknown = expect.stringMatching(idPattern);
  expect([path, bodyOf(init)]).toEqual([
    `${templatePath}/${template.templateId}/instantiate`,
    customize ? { appId, title, purpose, operationId } : { appId: generatedId, operationId },
  ]);
  expect(fetch.mock.calls.filter(([path]) => path === appsPath)).toHaveLength(2);
  expect(fetch.mock.calls.filter(([path]) => path === appPath)).toHaveLength(1);
  if (customize) {
    refocus();
    await waitFor(() => {
      expect(fetch.mock.calls.filter(([path]) => path === appsPath)).toHaveLength(3);
    });
    expect(savedApps()).toHaveValue(appId);
    expect(await composer.findByText("Held clauses (K3, 40D K9a)")).toBeVisible();
    expect(composer.getByText(heldClauses.join(", "))).toBeVisible();
  }
});

it("preserves unsaved template customization when the gallery refreshes on focus", async () => {
  const fetch = fixture();
  render(<AppComposerPanel />);
  await openTemplates();
  const choice = card(relativeValue.title);
  fireEvent.click(choice.getByRole("button", { name: "Customize & instantiate" }));
  const title = choice.getByLabelText(/^Title/);
  const purpose = choice.getByLabelText(/^Purpose/);
  fireEvent.change(title, { target: { value: "Unsaved starter" } });
  fireEvent.change(purpose, { target: { value: "Revisit the spread." } });
  refocus();
  await waitFor(() => {
    expect(fetch.mock.calls.filter(([path]) => path === templatePath)).toHaveLength(2);
  });
  expect(choice.getByLabelText(/^Title/)).toBe(title);
  expect(title).toHaveValue("Unsaved starter");
  expect(purpose).toHaveValue("Revisit the spread.");
  expect(writes(fetch)).toHaveLength(0);
});

it("replays an ambiguous template instantiation with the same app and operation IDs", async () => {
  let attempts = 0;
  const fetch = fixture((path) => {
    if (!path.endsWith("/instantiate")) return;
    if (++attempts === 1) return refusal(503, "unavailable");
    return created(relativeValue);
  });
  const onOpenApp = renderGallery();
  await screen.findByRole("heading", { name: relativeValue.title });
  fireEvent.click(defaults());
  expect(await screen.findByRole("alert")).toHaveTextContent("currently unavailable");
  expect(onOpenApp).not.toHaveBeenCalled();
  fireEvent.click(defaults());
  await waitFor(() => {
    expect(onOpenApp).toHaveBeenCalledTimes(1);
  });
  expect(writes(fetch)).toHaveLength(2);
  const first = bodyOf(writes(fetch)[0]?.[1]);
  expect(first).toMatchObject({
    appId: expect.stringMatching(/^tpl-rv-challenge-[a-f0-9]{16}$/) as unknown,
    operationId: expect.stringMatching(/^[a-f0-9-]{36}$/) as unknown,
  });
  expect(bodyOf(writes(fetch)[1]?.[1])).toEqual(first);
});
it("disables a method awaiting requalification while keeping other starters usable", async () => {
  const drift = { ...relativeValue, qualificationStatus: "unverified_requalification_required" };
  const response = Response.json({ ...gallery, templates: [drift, newIssue, earnings] });
  const fetch = fixture((path) => (path === templatePath ? response : undefined));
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
it("uses the generic grid for the held LL-2 even with an incomplete draft", async () => {
  const fields = [{ fieldId: "spread", label: "Spread", schemaSha256: "a".repeat(64) }];
  const catalogue = Response.json({
    methods: [],
    capabilities: [{ connectorId: "bonds", activeVersion: 1, fields }],
  });
  const fetch = fixture((path) => (path === cataloguePath ? catalogue : undefined));
  render(<AppComposerPanel />);
  fireEvent.change(await screen.findByLabelText("Add a field"), { target: { value: "0" } });
  expect(screen.getByLabelText(/^Title/)).toHaveValue("");
  await openTemplates();
  const loan = card("Leveraged loans grid (LL-2)");
  expect(loan.getByText("Held (LL-2 / V4-K16-14)")).toBeVisible();
  expect(loan.getByText(/Pending LL-2 approval/)).toBeVisible();
  const launch = loan.getByRole("button", { name: /Launch Leveraged Loans/ });
  expect(launch).toBeDisabled();
  fetch.mockClear();
  fireEvent.click(launch);
  fireEvent.click(loan.getByRole("button", { name: "Safe alternative" }));
  const note = screen.getByText(/does not satisfy V4-K16-14.*LL-2 remains held/);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(button("Run Trial-3"));
  await screen.findByText("This app or source is unavailable. Check your selection and try again.");
  fireEvent.click(button("Trial-3 Grid"));
  expect(note).not.toBeInTheDocument();
  fireEvent.click(button("Run Trial-3"));
  await screen.findByText("This app or source is unavailable. Check your selection and try again.");
  const trials = writes(fetch).filter(([path]) => path === `${appsPath}/trial-grid`);
  expect(trials.map(([, init]) => bodyOf(init))).toMatchObject([
    { definition: { title: "Generic Trial-3", blocks: [{ blockId: "clause_check" }] } },
    { definition: { title: "", blocks: [{ kind: "metric" }] } },
  ]);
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
  const response = refusal(status, code);
  const fetch = fixture((path) => (path.endsWith("/instantiate") ? response : undefined));
  const onOpenApp = renderGallery();
  await screen.findByRole("heading", { name: relativeValue.title });
  fireEvent.click(defaults());
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(onOpenApp).not.toHaveBeenCalled();
  expect(fetch).toHaveBeenCalledTimes(2);
});
it("recovers from dual post-create failures and defers focus through save and attach", async () => {
  const old = { ...receipt, appId: "old-app", title: "Old app" };
  let listReads = 0;
  let appReads = 0;
  let archived = false;
  const save = makeDeferred();
  const attach = makeDeferred();
  const app = { ...receipt, definition: { title: relativeValue.title, blocks: [context] } };
  const fetch = fixture((path) => {
    if (path === appsPath) {
      if (++listReads === 2) return refusal(503, "unavailable");
      const status = archived ? "archived" : "private";
      const current = { ...receipt, title: relativeValue.title, status };
      return Response.json({ apps: appReads >= 2 ? [old, current] : [old] });
    }
    if (path === `${appsPath}/${old.appId}`)
      return Response.json({ ...old, definition: { title: old.title, blocks: [context] } });
    if (path.endsWith("/instantiate")) return created(relativeValue);
    if (path === appPath)
      return ++appReads === 1 ? refusal(503, "unavailable") : Response.json(app);
    if (path === `${appPath}/versions`) return save.promise;
    if (path === `${appPath}/screen-ref`) return attach.promise;
  });
  render(<AppComposerPanel />);
  fireEvent.change(await screen.findByLabelText("Saved apps"), { target: { value: old.appId } });
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Save version" })).toBeEnabled();
  });
  await openTemplates();
  fireEvent.click(defaults());
  expect(await screen.findByRole("alert")).toHaveTextContent("Reopen it from Saved apps");
  expect(listReads).toBe(2);
  expect(savedApps()).toHaveValue("");
  expect(screen.getByRole("option", { name: relativeValue.title })).toHaveValue(appId);
  fireEvent.change(savedApps(), { target: { value: appId } });
  await waitFor(() => {
    expect(screen.getByLabelText(/^Title/)).toHaveValue(relativeValue.title);
    expect(button("Save version")).toBeEnabled();
  });
  expect(appReads).toBe(2);
  expect(writes(fetch)).toHaveLength(1);
  const form = screen.getByRole("form", { name: "App composer" });
  fireEvent.click(button("Save version"));
  refocus();
  expect(screen.getByRole("form", { name: "App composer" })).toBe(form);
  fireEvent.click(button("Save version"));
  expect(writes(fetch)).toHaveLength(2);
  save.resolve(Response.json({ ...receipt, rev: 2, version: 2 }));
  expect(await screen.findByText("Saved version 2.")).toBeVisible();
  await waitFor(() => {
    expect(button("Attach to screen")).toBeEnabled();
  });
  expect(savedApps()).toHaveValue(appId);
  fireEvent.change(screen.getByLabelText(/^Screen ID/), { target: { value: "screen-1" } });
  fireEvent.click(button("Attach to screen"));
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.getByRole("form", { name: "App composer" })).toBe(form);
  fireEvent.click(button("Attach to screen"));
  expect(writes(fetch)).toHaveLength(3);
  expect(bodyOf(writes(fetch).at(-1)?.[1])).toMatchObject({ expectedRev: 2, screenId: "screen-1" });
  archived = true;
  attach.resolve(Response.json({ ...receipt, rev: 3, version: 2 }));
  expect(await screen.findByText("App attached to screen.")).toBeVisible();
  await waitFor(() => {
    expect(screen.queryByRole("option", { name: relativeValue.title })).toBeNull();
  });
  expect(button("Save version")).toBeDisabled();
  expect(button("Attach to screen")).toBeDisabled();
  expect(appReads).toBe(2);
});
it.each([false, true])("defers focus during writes (viewer changed: %s)", async (switchViewer) => {
  const write = makeDeferred();
  const reload = makeDeferred();
  let galleryReads = 0;
  const fetch = fixture((path) => {
    if (path === templatePath && ++galleryReads > 1) return reload.promise;
    if (path.endsWith("/instantiate")) return write.promise;
  });
  const { rerender } = render(<AppComposerPanel viewerId={1} />);
  await openTemplates();
  fireEvent.click(button("Dismiss onboarding"));
  const useDefaults = defaults();
  fireEvent.click(useDefaults);
  refocus();
  expect(defaults()).toBe(useDefaults);
  expect(useDefaults).toBeDisabled();
  fireEvent.click(defaults());
  expect(button("Composer")).toBeDisabled();
  expect(writes(fetch)).toHaveLength(1);
  const catalogueReads = () => fetch.mock.calls.filter(([path]) => path === cataloguePath);
  expect(catalogueReads()).toHaveLength(1);
  expect(galleryReads).toBe(1);
  if (switchViewer) rerender(<AppComposerPanel viewerId={2} />);
  await act(async () => {
    write.resolve(created(relativeValue));
    await write.promise;
  });
  await waitFor(() => {
    expect(catalogueReads()).toHaveLength(2);
  });
  expect(screen.queryByRole("option", { name: relativeValue.title })).toBeNull();
  expect(fetch.mock.calls.some(([path]) => path === appPath)).toBe(!switchViewer);
  expect(galleryReads).toBe(switchViewer ? 1 : 2);
  if (switchViewer) return;
  fireEvent.click(button("Templates"));
  expect(screen.queryByRole("button", { name: "Use defaults" })).toBeNull();
  reload.resolve(Response.json({ ...gallery, templates: [relativeValue, earnings] }));
  expect(await screen.findByRole("heading", { name: earnings.title })).toBeVisible();
  expect(screen.queryByRole("heading", { name: newIssue.title })).toBeNull();
  expect(defaults()).toBeEnabled();
  expect(screen.queryByRole("region", { name: "App onboarding" })).toBeNull();
});
