import { describe, expect, it } from "vitest";
import { RequestError, type PriorInputs, type Reading } from "../api";
import { intakeDocuments, lostDraftText, storedForm } from "./intake";

const prior = (...names: string[]) => ({
  prior: { files: names.map((name) => ({ name, size: 1 })) } as unknown as PriorInputs,
});
const names = (rows: { name: string }[]) => rows.map((row) => row.name);

describe("storedForm", () => {
  it("mirrors filing.safe_name for each path part", () => {
    const file = (name: string) => new File(["x"], name);
    expect(storedForm(file("What next? Q3 2025.pdf"))).toBe("What next Q3 2025.pdf");
    expect(storedForm(file("Annual Report  2024.pdf"))).toBe("Annual Report 2024.pdf");
    expect(storedForm(file("a.pdf."))).toBe("a.pdf");
  });
});

describe("intakeDocuments earlier-run rows", () => {
  const reading = (over: Partial<Reading>) => ({ documents: [], ignored: [], ...over }) as Reading;
  it("keeps earlier files listed when a refused reading names only the refused file", () => {
    const { documentRows } = intakeDocuments(
      reading({ ignored: ["scan.pdf"] }),
      [],
      new Map(),
      prior("annual.pdf", "memo.docx"),
      [],
      true,
    );
    expect(names(documentRows).sort()).toEqual(["annual.pdf", "memo.docx", "scan.pdf"]);
  });
  it("lists a file the reading names once, even when the carry was not marked as run", () => {
    const { documentRows } = intakeDocuments(
      reading({ ignored: ["annual.pdf"] }),
      [],
      new Map(),
      prior("annual.pdf"),
      [],
      false,
    );
    expect(names(documentRows)).toEqual(["annual.pdf"]);
  });
});

describe("a draft the service lost", () => {
  const expired = new RequestError("unknown submission", 404);
  const lost =
    "This draft is unavailable and may have expired. Your answers and selected documents are still here. Continue the form or review the run again to create a new draft and re-upload the documents.";

  it("says the SEC filings must be added again only when the draft held some", () => {
    expect(lostDraftText(expired, true)).toBe(`${lost} Add the SEC filings again.`);
    expect(lostDraftText(expired, false)).toBe(lost);
  });

  it("adds nothing to a refusal that is not a lost draft", () => {
    expect(lostDraftText(new RequestError("a file is at most 50 MB", 400), true)).toBe(
      "a file is at most 50 MB",
    );
  });
});

describe("the documents a draft holds", () => {
  it("lists a fetched file whatever the reading says, once", () => {
    const name = "SEC 10-Q 2026-10-27 czr-20260930.htm";
    const reading: Reading = {
      error: "",
      documents: [{ source: `${name}.jsonl`, kind: "financial_report" }],
      ignored: [],
    };
    const rows = (read?: Reading) =>
      intakeDocuments(read, [], new Map(), undefined, [], false, {}, [name]).documentRows;
    expect(rows(undefined)).toEqual([{ name, stored: name, file: undefined }]);
    expect(rows(reading)).toEqual([{ name, stored: name, file: undefined }]);
  });
});
