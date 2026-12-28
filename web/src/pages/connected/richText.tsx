import type { ReactNode } from "react";
import { plainModuleNames } from "./publishedReport";

/** A table cell's `\|` escape is the table's, not the module's words. */
const unescaped = (text: string) => text.replaceAll("\\|", "|");
const stripStrayBold = (text: string) => text.replaceAll("**", "");

/** Draw marks and text in published handoffs; callers may supply a different name cleaner. */
export function richParts(
  value: string,
  clean = plainModuleNames,
  renderText?: (text: string) => ReactNode,
): ReactNode {
  const draw = (text: string) => (renderText ? renderText(text) : text);
  return value.split(/(\*\*(?:(?!\*\*)[\s\S])+?\*\*|`[^`]+`)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4)
      return <strong key={index}>{draw(clean(unescaped(part.slice(2, -2))))}</strong>;
    if (part.startsWith("`") && part.endsWith("`"))
      return <code key={index}>{draw(clean(unescaped(part.slice(1, -1))))}</code>;
    return draw(clean(unescaped(stripStrayBold(part))));
  });
}

/** The text richParts draws, without its marks. */
export function plainText(value: string): string {
  return value
    .replace(
      /\*\*((?:(?!\*\*)[\s\S])+?)\*\*|`([^`]+)`/g,
      (_, bold: string | undefined, code: string | undefined) => bold ?? code ?? "",
    )
    .replaceAll("**", "")
    .replaceAll("\\|", "|");
}
