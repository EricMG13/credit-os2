import { PageHeader } from "../../shell/PageHeader";
import { TextLink } from "../run/TextLink";
import { heading } from "./layout";

const walkthrough =
  "grid items-start gap-3 border-b border-secondary py-6 sm:grid-cols-[minmax(12rem,1fr)_2fr] sm:gap-8";
const steps = "list-decimal space-y-2 pl-5 text-body text-text-secondary marker:text-text-tertiary";

export function HelpPage({ signal, readOnly }: { signal: boolean; readOnly: boolean }) {
  return (
    <>
      <PageHeader title="Help" />
      <div className="max-w-5xl">
        <section className={walkthrough} aria-labelledby="help-report">
          <h2 id="help-report" className={heading}>
            Read an issuer report
          </h2>
          <ol className={steps}>
            <li>
              Open the <TextLink href="/">Library</TextLink>, select an issuer report and read the
              Overview for the credit view.
            </li>
            <li>
              Where a finding or figure has a source control, select it to trace the evidence.
              Choose Open in Evidence for source details.
            </li>
            <li>
              Open Deliverables in the report. If a tile is available, select it to download the
              file or open the print dialog for a purpose report.
            </li>
          </ol>
        </section>
        <section className={walkthrough} aria-labelledby="help-run">
          <h2 id="help-run" className={heading}>
            Prepare an issuer run
          </h2>
          <div className="grid gap-3">
            {readOnly && (
              <p className="text-small font-medium text-text-primary">
                Run setup and Submit are unavailable in this read-only preview.
              </p>
            )}
            <ol className={steps}>
              <li>
                {readOnly ? (
                  "In the connected app, open Start run"
                ) : (
                  <TextLink href="/start">Start a run</TextLink>
                )}
                , name the issuer and add its source documents.
              </li>
              <li>
                Choose the purpose and pathway, add context, then select Review run. Check the
                summary, spending cap and any limits that need a decision.
              </li>
              <li>
                Approve the summary, select Submit and confirm. A live run can spend up to the
                reviewed cap. A no-cost test makes no paid provider calls.
              </li>
              <li>
                {readOnly ? (
                  "Open Run activity in the connected app"
                ) : (
                  <>
                    Open <TextLink href="/runs">Run activity</TextLink>
                  </>
                )}{" "}
                to find the submitted run and check its progress.
              </li>
            </ol>
          </div>
        </section>
        <section className={walkthrough} aria-labelledby="help-signal">
          <h2 id="help-signal" className={heading}>
            Follow an issuer in Signal
          </h2>
          {signal && !readOnly ? (
            <ol className={steps}>
              <li>
                Open <TextLink href="/signal">Signal</TextLink>. When your profile offers Follow,
                select it beside an issuer or topic to see matching stories in For you.
              </li>
              <li>
                With a signed-in profile, open{" "}
                <TextLink href="/signal#/signal/main/settings/notifications">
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
            <p className="text-body text-text-secondary">
              Signal is unavailable here. On a service with Signal, follow an issuer or topic,
              choose notification events and review digest schedules.
            </p>
          )}
        </section>
      </div>
    </>
  );
}
