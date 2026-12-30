import { afterEach, expect, it, vi } from "vitest";
import { getContext, issuerContext } from "./api";

afterEach(() => vi.unstubAllGlobals());

it.each([true, false, undefined])("keeps IQ capability %s out of run summaries", async (flag) => {
  const template = {
    run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
    identity: { issuer_name: "", issuer_id: "" },
  };
  const served = flag === undefined ? template : { ...template, iq_inputs: flag };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(served)));

  const result = await getContext(new AbortController().signal);

  expect(result).toHaveProperty("iqInputs", flag === true);
  expect(result.template).toEqual(template);
  const contaminated = { ...result.template, iq_inputs: true };
  expect(issuerContext(contaminated)).not.toHaveProperty("iq_inputs");
});
