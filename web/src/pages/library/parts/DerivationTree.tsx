import { ChevronRight } from "@untitledui/icons";
import { InlineLimitation } from "@/clean-sheet/Limitations";
import { Missing } from "@/components/gap/Missing";
import { GapText } from "./GapText";
import type { TreeNode } from "../slice";

function Row({ node, cleanSheet }: { node: TreeNode; cleanSheet: boolean }) {
  return (
    <span className="flex min-w-0 flex-col text-small font-semibold text-text-primary">
      <span>
        {node.value === null ? (
          <span
            className={
              cleanSheet
                ? "font-medium text-gap-text"
                : "gap-hatch rounded-ds-xs px-1 font-medium text-gap-text"
            }
          >
            {node.label}
          </span>
        ) : (
          <span className="font-medium text-text-tertiary">{node.label}</span>
        )}{" "}
        {node.value === null ? <Missing /> : <span className="wrap-anywhere">{node.value}</span>}
      </span>
      {node.note === null ? null : (
        <span className="font-mono text-mono font-normal break-words text-text-tertiary">
          {node.note}
        </span>
      )}
    </span>
  );
}

const ROW = "flex items-start gap-2 rounded-ds-xs px-2 py-1.5";

/** A branch is a native `details`: Enter or Space on its summary opens and closes it. */
function Branch({ node, cleanSheet }: { node: TreeNode; cleanSheet: boolean }) {
  if (node.children.length === 0) {
    return (
      <li className={ROW}>
        <span className="w-4 flex-none" />
        <Row node={node} cleanSheet={cleanSheet} />
      </li>
    );
  }
  return (
    <li>
      <details open className="group/branch">
        <summary
          className={`${ROW} cursor-pointer list-none outline-hidden hover:bg-surface-subtle focus-visible:ring-2 focus-visible:ring-brand [&::-webkit-details-marker]:hidden`}
        >
          <ChevronRight
            aria-hidden="true"
            className="mt-0.5 size-4 flex-none text-text-tertiary transition-transform duration-150 group-open/branch:rotate-90 motion-reduce:transition-none"
          />
          <Row node={node} cleanSheet={cleanSheet} />
        </summary>
        <ul className="ml-4 border-l border-border-hairline pl-2">
          {node.children.map((child, index) => (
            <Branch key={`${String(index)}-${child.label}`} node={child} cleanSheet={cleanSheet} />
          ))}
        </ul>
      </details>
    </li>
  );
}

/** How a figure was derived, result first: the one tree the trace drawer and the Trace tab both draw. */
export function DerivationTree({
  node,
  label,
  cleanSheet = false,
}: {
  node: TreeNode;
  label?: string;
  cleanSheet?: boolean;
}) {
  // A root with nothing under it and nothing of its own is a derivation nobody recorded: say so.
  // (A null value is a different thing: a named figure that is missing, drawn in the row itself.)
  if (node.children.length === 0 && node.value?.trim() === "" && !node.note)
    return cleanSheet ? (
      <InlineLimitation>No derivation was recorded for this item.</InlineLimitation>
    ) : (
      <GapText>No derivation was recorded for this item.</GapText>
    );
  return (
    <ul aria-label={label}>
      <Branch node={node} cleanSheet={cleanSheet} />
    </ul>
  );
}
