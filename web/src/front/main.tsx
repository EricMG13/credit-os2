import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./theme.css";
import "./front.css";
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

createRoot(root).render(
  <StrictMode>
    <main className="ground">
      <Mark />
      <div className="panel">
        <SignInPanel onSignedIn={onSignedIn} />
      </div>
    </main>
  </StrictMode>,
);
