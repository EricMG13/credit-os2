import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./theme.css";
import "./front.css";
import { Mark } from "./Mark";

const root = document.getElementById("root");
if (!root) throw new Error("front page: #root is missing");

createRoot(root).render(
  <StrictMode>
    <div className="ground">
      <Mark />
    </div>
  </StrictMode>,
);
