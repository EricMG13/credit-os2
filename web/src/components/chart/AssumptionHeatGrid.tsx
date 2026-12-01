import styles from "./AssumptionHeatGrid.module.css";

type Cell = { value: number | null; display: string };

const comparable = (value: number | null | undefined): value is number =>
  typeof value === "number" && Number.isFinite(value);

export function AssumptionHeatGrid({
  basis,
  periods,
  rows,
}: {
  basis: string;
  periods: readonly string[];
  rows: readonly { name: string; cells: readonly Cell[] }[];
}) {
  return (
    <table className={styles.heat}>
      <thead>
        <tr>
          <th scope="col">{basis}</th>
          {periods.map((period) => (
            <th key={period} scope="col">
              {period}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, cells }) => {
          const figures = cells.flatMap(({ value }) => (comparable(value) ? [value] : []));
          const highest = Math.max(...figures);
          const varies = figures.length > 1 && highest !== Math.min(...figures);
          return (
            <tr key={name}>
              <th scope="row">{name}</th>
              {periods.map((period, index) => {
                const cell = cells[index];
                const heat =
                  varies && comparable(cell?.value)
                    ? cell.value === highest
                      ? "high"
                      : "low"
                    : undefined;
                return (
                  <td key={period} data-heat={heat}>
                    {cell?.display ?? "–"}
                  </td>
                );
              })}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
