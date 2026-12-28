import { expect, it } from "vitest";
import { type LibraryIssuerSummary, normalizeKey, withLinks } from "./libraryBridge";

const card = { name: "Acme Two" } as LibraryIssuerSummary;
const byKey = new Map([["k1", card]]);

// Each row: a name, and the space-joined output of the Signal store's own `tokens()`
// (src/deploy_workflow/signal/issuers.py), run once in Python and pasted here.
const PARITY: readonly (readonly [string, string])[] = [
  ["Société", "societe"],
  ["ﬁnco", "ﬁnco"],
  ["finco", "finco"],
  ["Acme ２", "acme ２"],
  ["Acme 2", "acme 2"],
  ["Acme Ⅱ", "acme ⅱ"],
  ["Acme II", "acme ii"],
  ["A.B. & Co.", "a b co"],
  ["Acme — Holdings", "acme holdings"],
  ["  ACME   Inc. ", "acme inc"],
  ["İstanbul Çelik", "istanbul celik"],
  ["Ａｃｍｅ", "ａｃｍｅ"],
  ["xy z", "xy z"],
  ["", ""],
];

it.each(PARITY)("folds %j as the store's tokens() does", (name, expected) => {
  expect(normalizeKey(name)).toBe(expected);
});

it("never gives an unlinked full-width name the card of a linked name the store keeps apart", () => {
  const map = withLinks(byKey, [{ name: "Acme 2", libraryKey: "k1" }]);
  expect(map.get(normalizeKey("Acme ２"))).toBeUndefined();
  expect(map.get(normalizeKey("Acme 2"))).toBe(card);
  expect(map.get(normalizeKey("ACME  2"))).toBe(card);
});
