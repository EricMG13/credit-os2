import { expect, it } from "vitest";
import { type LibraryIssuerSummary, withLinks } from "./libraryBridge";

const summary = (name: string) => ({ name }) as LibraryIssuerSummary;
const byKey = new Map([
  ["k1", summary("One")],
  ["k2", summary("Two")],
  ["k3", summary("Three")],
]);

it("leaves a Signal name unlinked when two like names point at different Library issuers", () => {
  const map = withLinks(byKey, [
    { name: "Acme Inc.", libraryKey: "k1" },
    { name: "Acme Inc", libraryKey: "k2" },
  ]);
  expect(map.size).toBe(0);
});

it("leaves the name unlinked whichever of two colliding names comes first", () => {
  const map = withLinks(byKey, [
    { name: "Acme Inc", libraryKey: "k2" },
    { name: "Acme Inc.", libraryKey: "k1" },
  ]);
  expect(map.size).toBe(0);
});

it("still links a single name, and a name repeated with the same Library issuer", () => {
  const map = withLinks(byKey, [
    { name: "Thor", libraryKey: "k3" },
    { name: "Acme Inc.", libraryKey: "k1" },
    { name: "Acme Inc", libraryKey: "k1" },
  ]);
  expect([...map.values()].map((v) => v.name).sort()).toEqual(["One", "Three"]);
});

it("alike names whose second Library issuer has no summary: neither links", () => {
  const map = withLinks(byKey, [
    { name: "Acme Inc", libraryKey: "k1" },
    { name: "ACME INC", libraryKey: "k9" },
  ]);
  expect(map.size).toBe(0);
});

it("alike names whose first Library issuer has no summary: neither links", () => {
  const map = withLinks(byKey, [
    { name: "ACME INC", libraryKey: "k9" },
    { name: "Acme Inc", libraryKey: "k1" },
  ]);
  expect(map.size).toBe(0);
});
