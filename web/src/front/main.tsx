import { StrictMode, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import "./theme.css";
import "./front.css";
import { Banner } from "./explainer/Banner";
import { Explainer } from "./explainer/Explainer";
import { scrollBehavior } from "./explainer/motion";
import { DotField } from "./field/DotField";
import { DEFAULT_PICTURE, type Picture } from "./field/scenes";
import { Mark } from "./Mark";
import { SignInPanel } from "./SignInPanel";

const root = document.getElementById("root");
if (!root) throw new Error("front page: #root is missing");

// There is no return address: a person who signs in always lands on the Workspace. The page leaves once.
let left = false;
const leave = () => {
  if (left) return;
  left = true;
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

// The explainer's "Sign in" goes back to the form, where the first field takes the focus.
const toSignIn = () => {
  window.scrollTo({ top: 0, behavior: scrollBehavior() });
  document.getElementById("front-email")?.focus({ preventScroll: true });
};

function Page() {
  const wide = useSyncExternalStore(watchWidth, isWide);
  const [signedIn, setSignedIn] = useState(false);
  const [animationPaused, setAnimationPaused] = useState(false);
  const [groundVisible, setGroundVisible] = useState(true);
  const ground = useRef<HTMLElement>(null);
  const [picture, setPicture] = useState<Picture>(DEFAULT_PICTURE);
  // A field that comes back starts on the symbol. The wide explainer then sends its current picture.
  if (!wide && picture !== DEFAULT_PICTURE) setPicture(DEFAULT_PICTURE);
  // The field sweeps first where there is one. Below 1024, or when the window narrows during the sweep (the
  // field is then gone and could not report), the page leaves at once.
  useEffect(() => {
    if (signedIn && !wide) leave();
  }, [signedIn, wide]);
  // The form can be taller than the window. Keep the short-window toggle clear until the whole
  // sign-in area has scrolled out, even when the explainer navigation is already visible.
  useEffect(() => {
    const element = ground.current;
    if (!wide || signedIn || !element || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry) setGroundVisible(entry.isIntersecting);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [wide, signedIn]);
  return (
    <>
      <main ref={ground} className="ground" data-visible={groundVisible} inert={signedIn}>
        {wide ? (
          <DotField
            picture={picture}
            sweeping={signedIn}
            onSwept={leave}
            paused={animationPaused}
          />
        ) : (
          <Mark />
        )}
        <div className={signedIn ? "panel leaving" : "panel"} inert={signedIn}>
          <SignInPanel
            onSignedIn={() => {
              setSignedIn(true);
            }}
          />
        </div>
        <Banner />
        {wide && !signedIn && (
          <button
            type="button"
            className="motion-toggle"
            onClick={() => {
              setAnimationPaused((paused) => !paused);
            }}
          >
            {animationPaused ? "Resume animation" : "Pause animation"}
          </button>
        )}
      </main>
      {!signedIn && <Explainer narrow={!wide} onSignIn={toSignIn} onPicture={setPicture} />}
    </>
  );
}

createRoot(root).render(
  <StrictMode>
    <Page />
  </StrictMode>,
);
