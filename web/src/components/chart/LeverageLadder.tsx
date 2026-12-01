import styles from "./LeverageLadder.module.css";

type LeverageRow = {
  name: string;
  earnings: string;
  leverage: string;
  position: number | null;
  change: string | null;
};

export function LeverageLadder({
  debt,
  maximum,
  rows,
}: {
  debt: string;
  maximum: number;
  rows: readonly LeverageRow[];
}) {
  const scaled = Number.isFinite(maximum) && maximum > 0;
  return (
    <div className={styles.ladder}>
      <p>
        Carrying debt <strong>{debt}</strong>
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">EBITDA basis</th>
            <th scope="col">EBITDA</th>
            <th scope="col">Leverage</th>
            <th scope="col">vs reported</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ name, earnings, leverage, position, change }) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{earnings}</td>
              <td>
                {scaled && position !== null && position >= 0 && position <= maximum && (
                  <span
                    className={styles.ladderBar}
                    aria-hidden="true"
                    style={{ width: `${String((position / maximum) * 100)}%` }}
                  />
                )}
                {leverage}
              </td>
              <td>{change ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
