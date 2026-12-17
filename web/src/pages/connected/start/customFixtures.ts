/**
 * The synthetic service's answers for the Start run page's custom selection tests.
 * Shared by `CustomRun.test.tsx`; `goldenFixtures.ts` is not edited.
 */
import { DOCUMENTS, ITEMS, TEMPLATE } from "./goldenFixtures";

export const CUSTOM_TEMPLATE = {
  ...TEMPLATE,
  submission_caps_usd: { ...TEMPLATE.submission_caps_usd, custom: "50" },
};

/** The summary the service issues for a custom run. */
export function customSummary(modules: readonly string[], extra: Record<string, unknown> = {}) {
  return {
    digest: "digest-custom-13",
    cap: "13",
    error: "",
    documents: DOCUMENTS,
    ignored: [],
    modules,
    items: ITEMS,
    omitted: [],
    omitted_titles: [],
    changes: "first run",
    lookup: [],
    web_lookup: false,
    web_search: false,
    model: "gpt",
    effort: "balanced",
    copilot_verified: true,
    prior: null,
    ...extra,
  };
}
