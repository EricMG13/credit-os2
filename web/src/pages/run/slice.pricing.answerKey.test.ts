import { withoutRunPricing } from "./slice";

it.each([
  ["Finished in 3 min 02 s, USD 1.00", "Finished in 3 min 02 s"],
  ["Finished in 3 min 02 s, USD 1.00.", "Finished in 3 min 02 s."],
  ["The run's cap is now USD 25, not the one the summary showed.", ""],
  ["The run stopped after spending USD 12.40.", ""],
  ["Spent USD 3.10 of USD 30.", ""],
  ["The run reached its cap of USD 25.00 and stopped.", ""],
])("hides legacy spend: %s", (saved, shown) => {
  expect(withoutRunPricing(saved)).toBe(shown);
});

it("keeps issuer bond prices", () => {
  const text = "Recovery stopped because the filing lists no bond prices.";
  expect(withoutRunPricing(text)).toBe(text);
});
