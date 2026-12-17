import type { CSSProperties } from "react";
import { at, type Dims } from "../field/scenes/grid";
import { traceGeo } from "../field/scenes/trace";
import {
  FILING_LABEL,
  FILING_METRIC,
  RATIO_LABEL,
  TABLE,
  TABLE_LABEL,
  TRACE_LEAD,
  TRACE_TITLE,
} from "./copy";

export const TRACE_BREAKS = [0.22, 0.5] as const;
export const TRACE_TARGETS = [0.11, 0.36, 0.75] as const;

interface Props {
  layout?: Dims;
  step?: number;
  choose?: (step: number) => void;
}

export function Trace({ layout, step = 0, choose }: Props) {
  const geo = layout && traceGeo(layout);
  const filingUnit = geo?.filingUnit ?? 0;
  const label = (index: number, name: string, style?: CSSProperties) =>
    choose ? (
      <button
        type="button"
        style={style}
        aria-current={step === index ? "step" : undefined}
        onClick={() => {
          choose(index);
        }}
      >
        {name}
      </button>
    ) : (
      <span>{name}</span>
    );
  return (
    <>
      <div
        className="head"
        style={layout && { left: layout.margin, width: Math.min(layout.width * 0.7, 900) }}
      >
        <h2>{TRACE_TITLE}</h2>
        <p>{TRACE_LEAD}</p>
      </div>
      <ol className="trace-steps" data-step={step}>
        <li>
          <strong className="trace-ratio">{at(TABLE, 4)[1]}</strong>
          {label(
            0,
            RATIO_LABEL,
            geo && { left: layout?.margin, top: geo.y + geo.fs * 0.5, width: geo.numW },
          )}
        </li>
        <li>
          <table
            className="trace-table"
            style={geo && { left: geo.tx, top: geo.y - 2.5 * geo.row, width: geo.tw }}
          >
            <caption>{label(1, TABLE_LABEL)}</caption>
            <tbody>
              {TABLE.map(([metric, value]) => (
                <tr key={metric} style={geo && { height: geo.row }}>
                  <th scope="row">{metric}</th>
                  <td>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </li>
        <li>
          <div
            className="filing-row"
            style={
              geo && {
                left: geo.px + 3 * filingUnit,
                top: geo.y - geo.ph / 2 + 17 * filingUnit,
                width: geo.pw - 6 * filingUnit,
                height: 6 * filingUnit,
              }
            }
          >
            <span>{FILING_METRIC}</span>
            <span>{at(TABLE, 3)[1]}</span>
          </div>
          {label(
            2,
            FILING_LABEL,
            geo && {
              left: geo.px,
              top: geo.y + geo.ph / 2 + 14,
              width: geo.pw,
            },
          )}
        </li>
      </ol>
    </>
  );
}
