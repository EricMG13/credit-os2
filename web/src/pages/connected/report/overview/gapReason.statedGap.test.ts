import { expect, it } from "vitest";
import { gapReason } from "./read";

it("reads the reason of every stated-gap wording the reader accepts", () => {
  expect(gapReason("Not calculable: negative EBITDA")).toBe("negative EBITDA");
  expect(gapReason("not applicable: no rated debt")).toBe("no rated debt");
  expect(gapReason("NOT SUPPLIED: restated")).toBe("restated");
  expect(gapReason("Not calculable:")).toBeNull();
});
