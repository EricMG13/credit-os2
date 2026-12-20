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

it.each([
  ["Finished in 3 min 02 s, USD 1.00, 2 retries.", "Finished in 3 min 02 s, 2 retries."],
  ["Finished in 3 min 02 s, USD 1,234, 2 retries.", "Finished in 3 min 02 s, 2 retries."],
  ["Finished in 3 min 02 s, $1.00; 2 retries.", "Finished in 3 min 02 s; 2 retries."],
  ["Provider's price changed.", ""],
  ["Provider's market pricing rose.", ""],
  ["Provider's call market pricing rose.", ""],
  ["Provider's current market pricing rose.", ""],
  ["Provider's issue price changed.", ""],
  ["Run's market pricing changed.", ""],
  ["Run's call issue price changed.", ""],
  ["Provider\u2019s call\u2019s pricing rose.", ""],
  ["Run's call price exceeded.", ""],
  ["Model's pricing changed.", ""],
  ["Token pricing changed.", ""],
  ["API price unavailable.", ""],
  ["Call price exceeded.", ""],
  ["Pricing unavailable.", ""],
  ["Provider fees and extra charges apply.", ""],
  ["The run charged extra for retries.", ""],
  ["Paid USD 2.00 for extra costs.", ""],
])("hides provider pricing and mid-clause amounts: %s", (saved, shown) => {
  expect(withoutRunPricing(saved)).toBe(shown);
});

it.each([
  "Share prices fell after the filing.",
  "Equity prices remained volatile.",
  "Loan prices softened in secondary trading.",
  "Note prices held near par.",
  "Debt prices rallied on the announcement.",
  "Market prices moved lower.",
  "The issue price was par.",
  "Oil prices and gas prices rose.",
  "Commodity prices stabilized while spot prices jumped.",
  "The sale price was disclosed in the filing.",
  "The model's bond prices were updated.",
  "The run stopped because the filing lists no bond prices.",
])("keeps issuer-domain price sentence: %s", (text) => {
  expect(withoutRunPricing(text)).toBe(text);
});
