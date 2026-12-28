import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { EvidenceSearchResults } from "./EvidenceSearch";
import type { SearchHit } from "./evidenceSearchModel";

afterEach(cleanup);

it("marks the typed word itself when an earlier letter lowercases to two code units", () => {
  const hit: SearchHit = {
    key: "k",
    title: "Hit",
    detail: "Türkiye İş Bankası revenue 5",
    href: "#evidence/x",
    trace: true,
  };
  const { container } = render(
    <EvidenceSearchResults found={{ lines: [hit], sources: [], gaps: [], words: ["revenue"] }} />,
  );
  expect(Array.from(container.querySelectorAll("mark"), (mark) => mark.textContent)).toEqual([
    "revenue",
  ]);
});
