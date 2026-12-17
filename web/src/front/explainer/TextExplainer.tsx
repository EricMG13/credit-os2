import { Closing } from "./Closing";
import {
  AI_TITLE,
  AUDIENCE,
  FLOW_TITLE,
  HEADLINE,
  LANES,
  LEAD,
  NAV,
  REPAIR,
  STAGES,
  STEPS,
} from "./copy";
import { Parts } from "./Parts";
import { Trace } from "./Trace";

export function TextExplainer({ label, onSignIn }: { label: string; onSignIn: () => void }) {
  return (
    <section id="explainer" className="what text-explainer" aria-label={label}>
      <section id="explainer-intro">
        <h2>{HEADLINE}</h2>
        <p>{LEAD}</p>
        <p>{AUDIENCE}</p>
        <ul className="chapter-links">
          {NAV.map(([key, caption]) => (
            <li key={key}>
              <a href={`#explainer-${key}`}>{caption}</a>
            </li>
          ))}
        </ul>
      </section>
      <section id="explainer-flow">
        <h2>{FLOW_TITLE}</h2>
        <ol>
          {STAGES.map(([name, rows, sentence]) => (
            <li key={name}>
              <h3>{name}</h3>
              <p>{sentence}</p>
              <ul>
                {rows.map((row) => (
                  <li key={row}>{row}</li>
                ))}
              </ul>
            </li>
          ))}
        </ol>
      </section>
      <section id="explainer-ai">
        <h2>{AI_TITLE}</h2>
        <p className="lane-labels">
          {LANES.map((name) => (
            <span key={name}>{name}</span>
          ))}
        </p>
        <ol>
          {STEPS.map(([name, sentence], index) => (
            <li key={name}>
              <h3>{name}</h3>
              <p>{sentence}</p>
              {index === 4 && <p>{REPAIR}</p>}
            </li>
          ))}
        </ol>
      </section>
      <section id="explainer-trace">
        <Trace />
      </section>
      <section id="explainer-parts">
        <Parts />
      </section>
      <Closing onSignIn={onSignIn} />
    </section>
  );
}
