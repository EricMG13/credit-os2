# CP-8 trajectory paragraphs carry no Lead line

Date: 2026-12-01 · Coordinator ruling, applied while integrating the CP-8 history stack with main.
Amends §3.2 item 1 of the redo redesign specification (the Lead rule).

CP-8's `### Cross-run trajectory & summary` section is exempt from the Lead check
(`prose_checks.lead_issues`). Each of its paragraphs quotes one earlier run's own lead conclusion
under a dated `Basis: Cross-run trajectory (...)` line, in chronological order, and
`changes_check` already checks it paragraph by paragraph (basis, direction, figures). A `Lead:`
line there would be a second statement the checker cannot tie to the quoted run. Every other
Findings section of CP-8 keeps the Lead rule.
