import { Fragment } from "react";
import { Alert } from "@/components/alert/Alert";
import type { SectorRvReadiness } from "../api";

function workbookStatus(
  replay: boolean,
  configured: boolean,
  liveRefresh: boolean,
  liveRun: boolean,
) {
  if (replay)
    return {
      tone: liveRun ? "warning" : "info",
      text: "Development replay. This workbook has static values and supplies no live Bloomberg prices.",
    } as const;
  if (!liveRefresh)
    return { tone: "info", text: "This test case skips the live Bloomberg refresh." } as const;
  if (!configured)
    return {
      tone: "warning",
      text: "Bloomberg refresh is not configured. This run will withhold stale workbook values.",
    } as const;
  return { tone: "info", text: "Refresh runs automatically on Submit." } as const;
}

export function SectorRvBanner({
  readiness,
  liveRun,
  caseKind,
}: {
  readiness?: SectorRvReadiness;
  liveRun: boolean;
  caseKind: string;
}) {
  if (!readiness?.workbooks.length) return null;
  const rows = readiness.workbooks.map((book) => ({
    book,
    status: workbookStatus(
      book.classification === "replay_fixture",
      readiness.refresh_configured,
      liveRun && caseKind !== "synthetic",
      liveRun,
    ),
  }));
  // One banner for all workbooks; it takes the most urgent tone any of them needs.
  const tone = rows.some((row) => row.status.tone === "warning") ? "warning" : "info";
  return (
    <Alert tone={tone} title="Sector relative value">
      {rows.map(({ book, status }, index) => (
        <div key={book.source_name} className={index > 0 ? "mt-3" : undefined}>
          <p>{status.text}</p>
          <p className="mt-1 wrap-anywhere">{book.source_name}</p>
          <p className="mt-1 tabular-nums">
            Observation dates:{" "}
            {book.observation_dates.length
              ? book.observation_dates.map((date, dateIndex) => (
                  <Fragment key={date}>
                    {dateIndex > 0 && ", "}
                    <time dateTime={date} className="whitespace-nowrap">
                      {date}
                    </time>
                  </Fragment>
                ))
              : "Not stated in the workbook."}
          </p>
        </div>
      ))}
    </Alert>
  );
}
