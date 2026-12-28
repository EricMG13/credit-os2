import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { readLibraryData } from "./data";
import "./index.css";
import { MotionRoot } from "./motion/MotionRoot";

const container = document.getElementById("root");
if (container === null) throw new Error("index.html has no #root element");

createRoot(container).render(
  <StrictMode>
    <MotionRoot>
      <App result={readLibraryData(window.CREDIT_OS_DATA)} />
    </MotionRoot>
  </StrictMode>,
);
