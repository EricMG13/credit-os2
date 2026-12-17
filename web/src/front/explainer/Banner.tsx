// The strip at the foot of the sign-in screen that leads to the explainer.
import { scrollBehavior } from "./motion";

export function Banner() {
  return (
    <button
      type="button"
      className="banner"
      onClick={() => {
        document.getElementById("explainer")?.scrollIntoView({ behavior: scrollBehavior() });
      }}
    >
      <span className="q">What is Credit OS?</span>
      <span>From an issuer’s filings to a credit view you can check</span>
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M5 9l7 7 7-7" />
      </svg>
    </button>
  );
}
