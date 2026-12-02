import { expect, it } from "vitest";
import { foundationSlots } from "./template";

it("S3-T4: the four gauge tiles span the row (G-6)", () => {
  expect(foundationSlots.find(({ id }) => id === "gauges")?.size).toBe("table");
});
