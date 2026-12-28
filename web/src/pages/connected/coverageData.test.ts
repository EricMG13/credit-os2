it("keeps the legacy fact type without exposing a runtime Coverage client", async () => {
  expect(Object.keys(await import("./coverageData"))).toEqual([]);
});
