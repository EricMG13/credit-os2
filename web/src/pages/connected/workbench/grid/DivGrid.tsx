import type { ComponentPropsWithRef } from "react";

type DivProps = ComponentPropsWithRef<"div">;

export function DivGrid({
  columns,
  style,
  role = "table",
  ...props
}: DivProps & { columns: string }) {
  return <div role={role} {...props} style={{ ...style, gridTemplateColumns: columns }} />;
}

export function GridGroup({ role = "rowgroup", ...props }: DivProps) {
  return <div role={role} {...props} />;
}

export function GridRow({ role = "row", ...props }: DivProps) {
  return <div role={role} {...props} />;
}

export function GridCell({ role = "cell", ...props }: DivProps) {
  return <div role={role} {...props} />;
}

export function GridSpacer({ height }: { height: number }) {
  return height > 0 ? <div aria-hidden="true" style={{ gridColumn: "1 / -1", height }} /> : null;
}
