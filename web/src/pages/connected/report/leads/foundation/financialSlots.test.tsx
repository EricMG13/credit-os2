import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { Modules } from "../../Modules";
import { entry, section, table } from "../../overview/rows.fixture";
import { leadProps } from "../fixtures/load";

afterEach(cleanup);

function modulePage(entry: OutputEntry, name: string) {
  const { run, view, snapshot } = leadProps(entry);
  const module = entry.output.module;
  return (
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module={module}
      view={{ ...view, modules: [{ id: module, name, state: "Delivered", outputs: [entry] }] }}
    />
  );
}

it("draws the stated year-over-year result and only reconciles complete bridge steps", () => {
  render(
    modulePage(
      entry(
        "CP-1B",
        [],
        [
          section(
            "Headline results",
            10,
            table(
              11,
              ["Measure", "FY2023", "FY2024", "Change", "Source"],
              [
                [
                  "Revenue",
                  "USD 6,585 million",
                  "USD 7,940 million",
                  "USD 1,355 million; 20.58%",
                  "filing.pdf",
                ],
              ],
            ),
          ),
          section(
            "Chart data: EBITDA variance",
            20,
            table(
              21,
              ["Step", "Amount", "Reporting unit", "Basis and limitation"],
              [
                ["FY23 EBITDA", "100", "USD millions", ""],
                ["Volume", "20", "USD millions", ""],
                ["FY24 EBITDA", "120", "USD millions", ""],
              ],
            ),
          ),
        ],
      ),
      "Earnings changes",
    ),
  );
  const results = within(screen.getByRole("region", { name: "Results" }));
  expect(results.getByRole("columnheader", { name: "Δ YoY" })).toBeVisible();
  expect(results.getByText("$7,940m")).toBeVisible();
  expect(results.getByText("$1,355m; 20.6%")).toBeVisible();
  expect(screen.getByRole("heading", { name: "EBITDA variance" })).toBeVisible();
});

it("switches between stated leverage cases and groups the written assessment for each add-back", () => {
  render(
    modulePage(
      entry(
        "CP-1D",
        [],
        [
          section(
            "T1D.6 Leverage Sensitivity",
            10,
            table(
              11,
              [
                "Metric",
                "On Reported EBITDA",
                "On Adjusted EBITDA",
                "On Quality-Adjusted EBITDA",
                "Delta (turns)",
              ],
              [
                [
                  "FY2024 inherited carrying debt 24880 / annual EBITDA",
                  "6.53x; denominator 3813",
                  "5.96x; denominator 4173",
                  "6.53x supported-only; denominator 3813",
                  "+0.57x versus issuer-adjusted",
                ],
                [
                  "Same debt if unresolved other is accepted",
                  "6.53x reference",
                  "5.96x reference",
                  "6.50x; denominator 3828",
                  "Not selected",
                ],
              ],
            ),
          ),
          section(
            "T1D.1 Add-Back Register",
            20,
            table(
              21,
              ["Add-Back ID", "Description", "Amount"],
              [
                ["AB-1", "Other", "15 US$m"],
                ["AB-2", "Cost", "−10 US$m"],
              ],
            ),
          ),
          section(
            "T1D.2 Achievability Assessment",
            30,
            table(
              31,
              ["Add-Back ID", "Assessment"],
              [
                ["AB-1", "Challenged; unresolved 15"],
                ["AB-2", "Rejected as recurring"],
              ],
            ),
          ),
        ],
      ),
      "Earnings quality",
    ),
  );
  const ladder = within(screen.getByRole("region", { name: "Leverage ladder" }));
  expect(ladder.getByText("Carrying debt 24,880")).toBeVisible();
  expect(ladder.queryByText(/0\.57x/)).toBeNull();
  fireEvent.click(
    ladder.getByRole("button", { name: "Same debt if unresolved other is accepted" }),
  );
  expect(ladder.getByText("6.50x")).toBeVisible();
  expect(ladder.getByText("3,828")).toBeVisible();
  const addBacks = within(screen.getByRole("region", { name: "Add-backs by support" }));
  expect(addBacks.getByRole("row", { name: /Other.*\$15m.*Challenged/ })).toBeVisible();
  expect(addBacks.getByRole("row", { name: /Cost.*\(\$10m\).*Rejected/ })).toBeVisible();
});

it("keeps the peer table in place when a range exists without published peer entities", () => {
  render(
    modulePage(
      entry(
        "CP-1C",
        [],
        [
          section(
            "Chart data: peer range — percent metrics",
            10,
            table(
              11,
              [
                "Metric",
                "Issuer",
                "Peer low",
                "Peer median",
                "Peer high",
                "Peer count",
                "Reporting unit",
              ],
              [["EBITDA margin", "21.0", "12.0", "18.5", "26.0", "7", "%"]],
            ),
          ),
        ],
      ),
      "Peer benchmark",
    ),
  );
  expect(screen.getByRole("region", { name: "Peer range" })).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Peers" })).getByText("–")).toBeVisible();
});

it("keeps the raw currency when chart pairs supply the results", () => {
  render(
    modulePage(
      entry(
        "CP-1B",
        [],
        [
          section(
            "Chart data: prior and current results",
            10,
            table(
              11,
              ["Measure", "Prior period", "Prior", "Current period", "Current", "Reporting unit"],
              [
                ["Revenue", "FY2023", "2,100", "FY2024", "2,250", "US$m"],
                ["Capital spending", "FY2023", "600", "FY2024", "570", "EUR millions"],
              ],
            ),
          ),
        ],
      ),
      "Earnings changes",
    ),
  );
  const results = within(screen.getByRole("region", { name: "Results" }));
  expect(results.getByRole("row", { name: /Revenue.*\$2,250m/ })).toBeVisible();
  expect(results.getByRole("row", { name: /Capital spending.*€570m.*\(€30m\)/ })).toBeVisible();
});
