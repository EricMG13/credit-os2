import type { OutputEntry } from "../../publishedReport";
import { modulePage } from "./lead.page";

export const ratingsPage = (entry: OutputEntry) =>
  modulePage(entry, "CP-2H", "Ratings & triggers", "2025-04-30");
