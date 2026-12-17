import type { CSSProperties } from "react";
import { at, type Dims } from "../field/scenes/grid";
import { SIGNAL_SOURCES, stageGeo } from "../field/scenes/parts";
import {
  CHANGE_LABELS,
  ISSUERS,
  LEVERAGE,
  PARTS,
  PARTS_TITLE,
  RUNS_LABEL,
  SIGNAL_NAMES,
  SPREAD,
  YOUR_ISSUERS,
} from "./copy";

export const PART_SCENES = ["coverage", "library", "signal", "runs"] as const;

function partLabels(layout?: Dims) {
  const stage = layout && stageGeo(layout);
  const changeLabel = (index: number) => CHANGE_LABELS[index < 2 ? 0 : 1];
  const rowY = (index: number) =>
    stage &&
    layout &&
    stage.y + ((index + 0.3) * stage.h) / ISSUERS.length + 2.5 * layout.cell - 10;
  return [
    <>
      <span style={stage && { left: stage.x + 14, top: stage.y - 4 }}>{SPREAD}</span>
      <span style={stage && { right: layout?.margin, top: stage.y + stage.h + 12 }}>
        {LEVERAGE}
      </span>
    </>,
    ISSUERS.map((issuer, index) => (
      <div key={issuer}>
        <span style={stage && { left: stage.x, top: rowY(index) }}>{issuer}</span>{" "}
        <span
          className={index < 2 ? "changed" : undefined}
          style={stage && { right: layout?.margin, top: rowY(index) }}
        >
          {changeLabel(index)}
        </span>
      </div>
    )),
    <>
      {SIGNAL_NAMES.map((name, index) => {
        const [x, y] = at(SIGNAL_SOURCES, index);
        const style: CSSProperties | undefined = stage &&
          layout && {
            [index < 3 ? "left" : "right"]:
              index < 3 ? stage.x + x * stage.w + 22 : layout.width - stage.x - x * stage.w + 22,
            top: stage.y + y * stage.h + at([-34, -34, 14, -34, -42, 14], index),
          };
        return (
          <span key={name} style={style}>
            {name}
          </span>
        );
      })}
      <strong style={stage && { left: stage.x + stage.w / 2, top: stage.y + stage.h / 2 }}>
        {YOUR_ISSUERS}
      </strong>
    </>,
    <span style={stage && { left: stage.x, top: stage.y + stage.h + 2 }}>{RUNS_LABEL}</span>,
  ];
}

interface Props {
  layout?: Dims;
  selected?: number;
  choose?: (index: number) => void;
}

export function Parts({ layout, selected = 0, choose }: Props) {
  const labels = partLabels(layout);
  return (
    <>
      <div
        className="part-list"
        style={layout && { left: layout.margin, width: layout.width * 0.4 - layout.margin }}
      >
        <h2>{PARTS_TITLE}</h2>
        <ol>
          {PARTS.map(([name, sentence], index) => {
            const current = index === selected;
            return (
              <li key={name} className={current ? "now" : undefined}>
                {choose ? (
                  <button
                    type="button"
                    aria-current={current ? "step" : undefined}
                    onClick={() => {
                      choose(index);
                    }}
                  >
                    {name}
                  </button>
                ) : (
                  <h3>{name}</h3>
                )}
                <p className="part-sentence">{sentence}</p>
                {!layout && <div className="part-labels">{labels[index]}</div>}
              </li>
            );
          })}
        </ol>
      </div>
      {layout &&
        labels.map((content, index) => (
          <div
            key={PART_SCENES[index]}
            className={index === selected ? "part-labels on" : "part-labels"}
          >
            {content}
          </div>
        ))}
    </>
  );
}
