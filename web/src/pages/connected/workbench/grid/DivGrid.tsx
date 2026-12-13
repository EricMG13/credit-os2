import type { ComponentPropsWithRef } from "react";

type DivProps = ComponentPropsWithRef<"div">;

export function DivGrid({ columns, style, ...props }: DivProps & { columns: string }) {
  return <div role="table" {...props} style={{ ...style, gridTemplateColumns: columns }} />;
}

export function GridGroup(props: DivProps) {
  return <div role="rowgroup" {...props} />;
}

export function GridRow(props: DivProps) {
  return <div role="row" {...props} />;
}

export function GridCell(props: DivProps) {
  return <div role="cell" {...props} />;
}

export function GridSpacer({ height }: { height: number }) {
  return height > 0 ? <div aria-hidden="true" style={{ gridColumn: "1 / -1", height }} /> : null;
}
