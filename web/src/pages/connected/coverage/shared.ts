import { containsReference, methodNote, readerText } from "../publishedReport";

/**
 * Module prose for a working page, by the reader's own rule: Markdown marks dropped and module
 * codes named; nothing when the text carries a source reference, which is read in Evidence.
 */
export function prose(text: string | undefined): string | null {
  const plain = (text ?? "").replaceAll("**", "").replaceAll("`", "").trim();
  return plain === "" || methodNote(plain) || containsReference(plain) ? null : readerText(plain);
}
