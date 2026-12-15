import { StrictMode, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import "./theme.css";
import "./front.css";
import { DotField } from "./field/DotField";
import { Mark } from "./Mark";
import { SignInPanel } from "./SignInPanel";

const root = document.getElementById("root");
if (!root) throw new Error("front page: #root is missing");

// There is no return address: a person who signs in always lands on the Workspace.
const onSignedIn = () => {
  window.location.assign("/workspace");
};

// A page restored by Back would keep its locked form: load it again, as a fresh sign-in form.
window.addEventListener("pageshow", (event) => {
  if (event.persisted) window.location.reload();
});

// From 1024 CSS pixels wide the symbol is the moving dot field; below, the small still symbol.
const WIDE = "(min-width: 1024px)";
const watchWidth = (notify: () => void) => {
  const query = window.matchMedia(WIDE);
  query.addEventListener("change", notify);
  return () => {
    query.removeEventListener("change", notify);
  };
};
const isWide = () => window.matchMedia(WIDE).matches;

function Page() {
  const wide = useSyncExternalStore(watchWidth, isWide);
  return (
    <main className="ground">
      {wide ? <DotField sweeping={false} onSwept={onSignedIn} /> : <Mark />}
      <div className="panel">
        <SignInPanel onSignedIn={onSignedIn} />
      </div>
    </main>
  );
}

createRoot(root).render(
  <StrictMode>
    <Page />
  </StrictMode>,
);
