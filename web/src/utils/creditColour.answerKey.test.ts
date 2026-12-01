import { expect, it } from "vitest";
import { temperatureMark } from "./creditColour";

it("marks gross leverage in the warm band", () => {
  expect(temperatureMark("grossLeverage", "6.57")).toEqual({
    level: "warm",
    band: "5.5x–7.0x warm band",
  });
});

it("marks gross leverage at 7.0x as hot", () => {
  expect(temperatureMark("grossLeverage", "7.00")).toEqual({
    level: "hot",
    band: "7.0x and above: hot band",
  });
});

it("marks nothing below the warm band", () => {
  expect(temperatureMark("grossLeverage", "5.49")).toBeNull();
});

it("treats a missing value as no mark, not zero", () => {
  expect(temperatureMark("grossLeverage", null)).toBeNull();
});

it("marks interest cover of 2.00x as warm", () => {
  expect(temperatureMark("interestCover", "2.00")).toEqual({
    level: "warm",
    band: "2.0x–2.5x warm band",
  });
});

it("marks interest cover below 2.0x as hot", () => {
  expect(temperatureMark("interestCover", "1.99")).toMatchObject({ level: "hot" });
});

it("marks nothing at interest cover of 2.50x", () => {
  expect(temperatureMark("interestCover", "2.50")).toBeNull();
});
