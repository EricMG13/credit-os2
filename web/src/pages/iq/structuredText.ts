export type Inline = { kind: "text" | "bold" | "italic" | "code"; text: string };
type Alignment = "left" | "center" | "right";
export type Block =
  | { kind: "paragraph" | "quote"; content: Inline[] }
  | { kind: "heading"; level: "h2" | "h3" | "h4"; content: Inline[] }
  | { kind: "list"; start?: number; items: { depth: number; num?: number; content: Inline[] }[] }
  | { kind: "table"; header: Inline[][]; align: Alignment[]; rows: Inline[][][] }
  | { kind: "code"; language: string; text: string }
  | { kind: "rule" };

const LITERAL = /`([^`\n]+)`|<\/?[A-Za-z][^<>\n]*>/;
const PRODUCT = /(?<=\p{N}[^\S\r\n]+\*)\p{N}(?:[^*\n]*\p{N})?\*[^\S\r\n]+\p{N}/u;
const OPEN = RegExp(`(?<![\\p{L}\\p{N}_*)\\]}%])(\\*\\*?)(?![\\s*]|${PRODUCT.source})`, "u");
const CLOSE = /(?![\p{L}\p{N}_*([{%])/u;
const INLINE = RegExp(`${LITERAL.source}|${OPEN.source}([^*\\n]+)(?<!\\s)\\2${CLOSE.source}`, "gu");
const LINE_BREAK = /\r\n?|\n/;
const HEADING = /^\s*(#{1,6})\s+(\S.*)$/;
const FENCE = /^\s*(`{3,})([^`]*)$/;
const FENCE_CLOSE = /^`+$/;
const SPACE = /\s+/;
const QUOTE = /^\s*>[ \t]?(.*)$/;
const RULE = /^\s*(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$/;
const LIST = /^([ \t]*)(?:[-+*]|(\d{1,9})[.)])[ \t]+(\S.*)$/;
const ALIGNMENT = /^:?-+:?$/;
const TABLE_TOKEN = /\\[\\|]|`[^`]+`|\|/g;

function inline(value: string): Inline[] {
  const nodes: Inline[] = [];
  let cursor = 0;
  for (const match of value.matchAll(INLINE)) {
    const { 0: token, 1: code, 2: marker, 3: emphasis, index } = match;
    if (index > cursor) nodes.push({ kind: "text", text: value.slice(cursor, index) });
    if (emphasis) nodes.push({ kind: marker === "**" ? "bold" : "italic", text: emphasis });
    else nodes.push({ kind: code ? "code" : "text", text: code ?? token });
    cursor = index + token.length;
  }
  if (cursor < value.length) nodes.push({ kind: "text", text: value.slice(cursor) });
  return nodes;
}

function tableCells(line: string): string[] {
  const value = line.trim();
  const cells: string[] = [];
  let cell = "";
  let cursor = 0;
  for (const { 0: token, index } of value.matchAll(TABLE_TOKEN)) {
    cell += value.slice(cursor, index);
    cursor = index + token.length;
    if (token === "|") {
      if (index !== 0) cells.push(cell.trim());
      cell = "";
    } else {
      cell += token.startsWith("\\") ? token.slice(1) : token;
    }
  }
  if (cursor < value.length || cell) cells.push((cell + value.slice(cursor)).trim());
  return cells;
}

function readTable(lines: string[], start: number, line: string): [Block, number] | undefined {
  const separator = lines[start + 1];
  if (!line.includes("|") || !separator?.includes("|")) return;
  const columns = tableCells(separator);
  if (!columns.length || !columns.every((cell) => ALIGNMENT.test(cell))) return;
  const header = tableCells(line);
  if (header.length !== columns.length) return;
  const align = columns.map<Alignment>((cell) => {
    if (!cell.endsWith(":")) return "left";
    return cell.startsWith(":") ? "center" : "right";
  });
  const rows: Inline[][][] = [];
  let end = start + 2;
  for (; end < lines.length; end += 1) {
    const row = lines[end];
    if (!row?.includes("|") || HEADING.test(row) || LIST.test(row)) break;
    if (QUOTE.test(row) || FENCE.test(row)) break;
    const cells = tableCells(row);
    if (cells.length > header.length) break;
    rows.push(header.map((_, index) => inline(cells[index] ?? "")));
  }
  return [{ kind: "table", header: header.map(inline), align, rows }, end];
}

function readBlock(lines: string[], start: number, line: string): [Block, number] | undefined {
  const fence = FENCE.exec(line);
  if (fence?.[1]) {
    let end = start + 1;
    while (end < lines.length) {
      const candidate = lines[end]?.trim() ?? "";
      if (candidate.length >= fence[1].length && FENCE_CLOSE.test(candidate)) break;
      end += 1;
    }
    const language = fence[2]?.trim().split(SPACE, 1)[0] ?? "";
    return [{ kind: "code", language, text: lines.slice(start + 1, end).join("\n") }, end + 1];
  }
  if (RULE.test(line)) return [{ kind: "rule" }, start + 1];
  const heading = HEADING.exec(line);
  if (heading?.[1] && heading[2]) {
    const level = heading[1].length < 3 ? "h2" : heading[1].length === 3 ? "h3" : "h4";
    return [{ kind: "heading", level, content: inline(heading[2]) }, start + 1];
  }
  const list = LIST.exec(line);
  if (list) {
    const items: Extract<Block, { kind: "list" }>["items"] = [];
    let end = start;
    while (end < lines.length && !RULE.test(lines[end] ?? "")) {
      const item = LIST.exec(lines[end] ?? "");
      if (!item?.[3] || Boolean(item[2]) !== Boolean(list[2])) break;
      const indent = item[1]?.replaceAll("\t", "    ").length ?? 0;
      const num = item[2] ? Number(item[2]) : undefined;
      items.push({ depth: Math.min(Math.floor(indent / 2), 4), num, content: inline(item[3]) });
      end += 1;
    }
    return [{ kind: "list", items, start: list[2] ? Number(list[2]) : undefined }, end];
  }
  if (QUOTE.test(line)) {
    const quote: string[] = [];
    let end = start;
    for (; end < lines.length; end += 1) {
      const part = QUOTE.exec(lines[end] ?? "")?.[1];
      if (part === undefined) break;
      quote.push(part);
    }
    return [{ kind: "quote", content: inline(quote.join("\n")) }, end];
  }
  return readTable(lines, start, line);
}

export function parseStructuredText(value: string): Block[] {
  const lines = value.split(LINE_BREAK);
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  for (let index = 0; index < lines.length; ) {
    const line = lines[index] ?? "";
    const nonblank = Boolean(line.trim());
    const block = nonblank ? readBlock(lines, index, line) : undefined;
    if (nonblank && !block) {
      paragraph.push(line);
    } else if (paragraph.length) {
      blocks.push({ kind: "paragraph", content: inline(paragraph.join("\n")) });
      paragraph = [];
    }
    if (block) blocks.push(block[0]);
    index = block ? block[1] : index + 1;
  }
  if (paragraph.length) blocks.push({ kind: "paragraph", content: inline(paragraph.join("\n")) });
  return blocks;
}
