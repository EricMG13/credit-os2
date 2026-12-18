import { Fragment } from "react";
import {
  ANALYSTS,
  ANALYSTS_GAIN,
  DECISION,
  DECISION_LIMIT,
  GAIN_TITLE,
  GAP,
  GAP_LIMIT,
  LIMITS_TITLE,
  MANAGERS,
  MANAGERS_GAIN,
  REVIEWERS,
  REVIEWERS_GAIN,
  SIGN_IN,
  RUN_START,
  RUN_APPROVAL,
} from "./copy";

const AUDIENCES = [
  [MANAGERS, MANAGERS_GAIN],
  [ANALYSTS, ANALYSTS_GAIN],
  [REVIEWERS, REVIEWERS_GAIN],
];
const LIMITS = [
  [GAP, GAP_LIMIT],
  [RUN_START, RUN_APPROVAL],
  [DECISION, DECISION_LIMIT],
];

export function Closing({ onSignIn }: { onSignIn: () => void }) {
  return (
    <section id="explainer-gain" className="gain">
      <div className="gain-copy">
        <h2>{GAIN_TITLE}</h2>
        <dl>
          {AUDIENCES.map(([who, gain]) => (
            <Fragment key={who}>
              <dt>{who}</dt>
              <dd>{gain}</dd>
            </Fragment>
          ))}
        </dl>
        <h2>{LIMITS_TITLE}</h2>
        <ul className="limits">
          {LIMITS.map(([label, sentence]) => (
            <li key={label}>
              <b>{label}</b> {sentence}
            </li>
          ))}
        </ul>
        <button type="button" className="primary" onClick={onSignIn}>
          {SIGN_IN}
        </button>
      </div>
    </section>
  );
}
