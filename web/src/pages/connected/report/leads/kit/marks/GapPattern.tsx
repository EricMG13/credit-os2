/** The diagonal hatch a gap mark is filled with inside an SVG; `id` is unique per figure. */
export function GapPattern({ id }: { id: string }) {
  return (
    <pattern
      id={id}
      width="6"
      height="6"
      patternUnits="userSpaceOnUse"
      patternTransform="rotate(45)"
    >
      <rect width="6" height="6" className="fill-surface-canvas" />
      <line x1="0" y1="0" x2="0" y2="6" strokeWidth="1.5" className="stroke-border-container" />
    </pattern>
  );
}
