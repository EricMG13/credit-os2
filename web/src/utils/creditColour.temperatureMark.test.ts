import { expect, it } from "vitest";
import { temperatureMark } from "./creditColour";

it("writes the hot band for a lower-is-riskier metric as 'below'", () => {
  expect(temperatureMark("interestCover", "1.99")).toEqual({
    level: "hot",
    band: "below 2.0x: hot band",
  });
});

it("writes percentage bands with %", () => {
  expect(temperatureMark("covenantHeadroom", "10")).toEqual({
    level: "warm",
    band: "5%–15% warm band",
  });
  expect(temperatureMark("covenantHeadroom", "4")).toEqual({
    level: "hot",
    band: "below 5%: hot band",
  });
});

it("follows admin bands in the same words", () => {
  const bands = { grossLeverage: { risk: "higher", warm: "4.0", hot: "6.0" } } as const;
  expect(temperatureMark("grossLeverage", "4.5", bands)).toEqual({
    level: "warm",
    band: "4.0x–6.0x warm band",
  });
});
