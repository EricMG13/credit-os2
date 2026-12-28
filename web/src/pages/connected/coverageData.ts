export type Fact = {
  field: string;
  issuer: string;
  run: string;
  period: string | null;
  row: string | null;
  text: string;
  at: number | null;
  gap?: boolean;
  /** The column heading as the module wrote it, where it is the adjusted twin of the field's. */
  heading?: string;
  /** A row table's Direction cell as the module wrote it ("Passes below"); period tables carry none. */
  direction?: string;
  unit?: string;
  basis?: string;
  /** The table's typed Quote date cell, kept distinct from the run's as-of date. */
  quoteDate?: string;
  impact?: string;
  confidence?: string;
  /** Typed fact: its Field cell as written, the written qualifier, and why a gap is one. */
  typed?: boolean;
  qualifier?: string;
  written?: string;
  reason?: string;
  /** The period group the fact joins (`periodGroups`), where its Period is one of the issuer's. */
  group?: string;
  /** An older chart fact re-stated under its typed field: the chart field it came from. */
  mappedFrom?: string;
  line: number;
  output: string;
  sha256: string;
};
