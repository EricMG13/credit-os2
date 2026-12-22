import { describe, expect, it } from "vitest";
import { RequestError, type PriorInputs, type Reading } from "../api";
import { intakeDocuments, lostDraftText, startingDraftContext, storedForm } from "./intake";

const prior = (...names: string[]) => ({
  prior: { files: names.map((name) => ({ name, size: 1 })) } as unknown as PriorInputs,
});
const names = (rows: { name: string }[]) => rows.map((row) => row.name);

describe("startingDraftContext for relative value", () => {
  const profiles = { relative_value: { typical_minutes: null, depth: 2 } };
  const draft = {
    id: "draft-1",
    issuerKey: "id:example-issuer",
    issuerName: "Example Issuer",
    purpose: "relative_value",
    label: "public",
    state: "draft",
  } as const;

  it.each([
    ["a primary template", "primary", undefined, "primary"],
    ["an explicit primary draft", "secondary", { run_type: "primary" }, "primary"],
    ["an explicit secondary draft", "primary", { run_type: "secondary" }, "secondary"],
    ["an explicit research draft", "secondary", { run_type: "research" }, "research"],
    ["an unspecified draft and template", undefined, undefined, "secondary"],
    ["the usual research template", "research", undefined, "secondary"],
    ["an incompatible earnings value", "research", { run_type: "earnings" }, "secondary"],
    ["an invalid value on a primary template", "primary", { run_type: null }, "primary"],
  ] as const)("prefills the market view for %s", (_case, templateType, draftRun, expected) => {
    const template = {
      run: { as_of: "", case_kind: "public", pathway: "credit_snapshot", run_type: templateType },
      identity: { issuer_name: "", issuer_id: "" },
    };
    const authorizedDraft = { ...draft, ...draftRun };
    expect(startingDraftContext(template, profiles, authorizedDraft)?.run.run_type).toBe(expected);
  });
});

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
