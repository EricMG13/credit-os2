import { useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { PageHeader } from "../../shell/PageHeader";
import { TextLink } from "../run/TextLink";
import { field, heading } from "./layout";

const walkthrough =
  "grid items-start gap-3 border-b border-secondary py-6 sm:grid-cols-[minmax(12rem,1fr)_2fr] sm:gap-8";
const steps =
  "max-w-prose list-decimal space-y-2 pl-5 text-body text-text-secondary marker:text-text-small-strong [&_a]:align-middle";

const GLOSSARY_TITLE = "Glossary";
const HOSTED_ACCESS =
  "Use your work email and personal passcode to sign in. An Admin sends your one-time invite and can reset your access.";
const LOCAL_ACCESS =
  "Local work-PC mode signs this device in automatically using the local profile configured when the service starts.";

const GLOSSARY = [
  {
    term: "Status pills [R] [F] [C] [M] [S]",
    detail:
      "Readiness indicators on Library rows: [R] Report status, [F] Forecast availability, [C] Covenants and legal terms, [M] Market pricing match (RV book), [S] Signal updates in the last 7 days. A report may be partial, a forecast may be withheld, and a chip can show when an item is unavailable.",
  },
  {
    term: "RV book",
    detail:
      "Desk relative-value workbook whose file path you set in Settings under Market file. It matches peer spreads, ratings, and liquidity across issuers.",
  },
  {
    term: "Clearance",
    detail:
      "Evidence validation gate deciding whether a run's sources and cross-document checks pass, pass with remediation, or stop.",
  },
  {
    term: "Watchlist",
    detail:
      "A saved group of issuers for monitoring in Coverage. A committee stance can also place an issuer on watch for closer credit review.",
  },
  {
    term: "Pathways",
    detail:
      "Pre-configured analytical scopes (Lite, Full, Deep, or Purpose pathways such as Earnings Update or Relative Value) with distinct module lists.",
  },
  {
    term: "Not assessable",
    detail:
      "A module whose checks refused an answer because required executed documents or verifiable inputs were missing.",
  },
  {
    term: "Trace drawer",
    detail:
      "Source provenance drawer attached to findings and figures, showing exact source citations, formulas, and raw operands outside narrative prose.",
  },
] as const;

type HelpSection = {
  id: string;
  title: string;
  keywords: string;
  render: () => ReactNode;
};

export function HelpPage({ signal, readOnly }: { signal: boolean; readOnly: boolean }) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const glossary = GLOSSARY_TITLE.toLowerCase().includes(needle)
    ? GLOSSARY
    : GLOSSARY.filter(({ term, detail }) => `${term} ${detail}`.toLowerCase().includes(needle));

  const sections: HelpSection[] = [
    {
      id: "help-report",
      title: "Read an issuer report",
      keywords: "library overview trace evidence deliverables download print credit view",
      render: () => (
        <ol className={steps}>
          <li>
            Open the{" "}
            <TextLink href="/" className="min-h-8">
              Library
            </TextLink>
            , select an issuer report and read the Overview for the credit view.
          </li>
          <li>
            Where a finding or figure has a source control, select it to trace the evidence. Choose
            Open in Evidence for source details.
          </li>
          <li>
            Open Deliverables in the report. If a tile is available, select it to download the file
            or open the print dialog for a purpose report.
          </li>
        </ol>
      ),
    },
    {
      id: "help-run",
      title: "Prepare an issuer run",
      keywords: "start run submit pathway review run activity resume stopped files preview",
      render: () => (
        <div className="grid gap-3">
          {readOnly && (
            <p className="max-w-prose text-small font-medium text-text-primary">
              Run setup and Submit are unavailable in this read-only preview.
            </p>
          )}
          <ol className={steps}>
            <li>
              {readOnly ? (
                "In the connected app, open Start run"
              ) : (
                <TextLink href="/start" className="min-h-8">
                  Start a run
                </TextLink>
              )}
              , name the issuer and add its source documents.
            </li>
            <li>
              Choose the purpose and pathway, add context, then select Review run. Check the summary
              and any limits that need a decision.
            </li>
            <li>
              Approve the summary, select Submit and confirm. A live run calls the configured model
              provider. A no-cost test makes no paid provider calls.
            </li>
            <li>
              {readOnly ? (
                "Open Run activity in the connected app"
              ) : (
                <>
                  Open{" "}
                  <TextLink href="/runs" className="min-h-8">
                    Run activity
                  </TextLink>
                </>
              )}{" "}
              to find the submitted run and check its progress.
            </li>
          </ol>
        </div>
      ),
    },
    {
      id: "help-signal",
      title: "Follow an issuer in Signal",
      keywords: "signal follow topic for you notifications digests stories sources",
      render: () =>
        signal && !readOnly ? (
          <ol className={steps}>
            <li>
              Open{" "}
              <TextLink href="/signal" className="min-h-8">
                Signal
              </TextLink>
              . When your profile offers Follow, select it beside an issuer or topic to see matching
              stories in For you.
            </li>
            <li>
              With a signed-in profile, open{" "}
              <TextLink href="/signal#/signal/main/settings/notifications" className="min-h-8">
                Notifications
              </TextLink>{" "}
              to choose which events reach you in Signal.
            </li>
            <li>
              If Digests appears in Signal settings, open it to review digest schedules and the
              stories they cover.
            </li>
          </ol>
        ) : (
          <p className="max-w-prose text-body text-text-secondary">
            Signal is unavailable here. On a service with Signal, follow an issuer or topic, choose
            notification events and review digest schedules.
          </p>
        ),
    },
    {
      id: "help-access",
      title: "Sign-in & local work-PC mode",
      keywords: `account settings role invite code ${HOSTED_ACCESS} ${LOCAL_ACCESS}`.toLowerCase(),
      render: () => (
        <div className="max-w-prose space-y-2 text-body text-text-secondary">
          <p>{HOSTED_ACCESS}</p>
          <p>{LOCAL_ACCESS}</p>
        </div>
      ),
    },
    {
      id: "help-glossary",
      title: GLOSSARY_TITLE,
      keywords: glossary
        .map((item) => `${item.term} ${item.detail}`)
        .join(" ")
        .toLowerCase(),
      render: () => (
        <dl className="max-w-prose space-y-3">
          {glossary.map((item) => (
            <div key={item.term} className="grid gap-0.5">
              <dt className="text-small font-semibold text-text-primary">{item.term}</dt>
              <dd className="text-body text-text-secondary">{item.detail}</dd>
            </div>
          ))}
        </dl>
      ),
    },
  ];

  const visible = needle
    ? sections.filter(
        (section) =>
          section.title.toLowerCase().includes(needle) || section.keywords.includes(needle),
      )
    : sections;

  return (
    <>
      <div className="w-full max-w-5xl">
        <PageHeader title="Help" />
      </div>
      <div className="max-w-5xl">
        <div className="border-b border-secondary py-4">
          <label htmlFor="help-search" className="sr-only">
            Filter help topics
          </label>
          <div className="flex max-w-md items-center gap-2">
            <input
              id="help-search"
              type="search"
              aria-label="Filter help topics"
              placeholder="Filter topics and glossary"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape" && query !== "") {
                  event.preventDefault();
                  setQuery("");
                }
              }}
              className={`${field} min-h-8`}
            />
            {query !== "" && (
              <Button
                type="button"
                size="sm"
                color="secondary"
                onPress={() => {
                  setQuery("");
                }}
              >
                Clear search
              </Button>
            )}
          </div>
        </div>
        {visible.length === 0 ? (
          <div className="py-8">
            <p className="max-w-prose text-body text-text-secondary">
              {`No help topics match "${query.trim()}".`}
            </p>
          </div>
        ) : (
          visible.map((section) => (
            <section key={section.id} className={walkthrough} aria-labelledby={section.id}>
              <h2 id={section.id} className={heading}>
                {section.title}
              </h2>
              {section.render()}
            </section>
          ))
        )}
      </div>
    </>
  );
}
