# Ruling: the desk's updated RV sheet

**Status:** owner decisions D1055, D1056 and D1062 given 2026-12-14; the owner said "yes" to building the reader update and answered D1054. Revision 2 (plan review applied). C1 to C10 are the coordinator's rulings (decision IDs assigned by the coordinator when it records them); the owner may override any of them.
**Date:** 2026-12-14. **By:** owner (D1054 to D1056, D1062), coordinator (C1 to C10); drafted by the coordinator's architect.
**Spec:** `docs/superpowers/specs/2026-12-14-rv-sheet-update.md`. **Plan:** `docs/superpowers/plans/2026-12-14-rv-sheet-update.md`.

This record lifts no paid-run pause, changes no cap, authorises no provider call and no merge. It rests only on the owner's screenshots of 14-Dec-26; the workbook itself was not read.

## 1. Owner decisions

| ID | Decision |
|---|---|
| D1055 | The sheet's own relative-value columns (Peer 3Y DM, Peer Basis, DM vs Peer, RV Signal) are left out of pathways (runs). Coverage may use them. |
| D1056 | The whole sheet is in US dollars. The one EUR row is an error in the sheet. |
| D1062 | No xloop for this work. |
| D1054 | Hidden column D is `Borrower Name`. It stays a required header. |

## 2. Coordinator rulings

| ID | Ruling |
|---|---|
| C1 | Ratings. On a `Loans` sheet `Rating` is the combined column as today, or the pair `Moody's Rating` + `S&P Rating`, joined in that order as `<Moody's> / <S&P>` under `Rating`. A dash half is kept (`B2 / -`); a blank half is joined as `-`; `row_ratings` leaves a dash half out. Both halves blank or dash: not supplied. One of the pair alone, or either beside a combined column: refused. The headers map shows both written headers. |
| C2 | Dashes. On the two sheets of a `Loans` book only, a cell whose whole trimmed text is `-` is not supplied (`RvValue(None, token="-")`) in text columns, as it already is in number and date columns. Legacy books are unchanged. The rating halves are joined from the cell text before this rule. In the Credit Snapshot's own reader a Bloomberg ID of exactly `-` is not an identifier, as a blank one is not. |
| C3 | Every `Loans` row is a loan, whatever its Loan Type. Where the instrument's name is drawn (Coverage instrument, recommendation name and ranking name, compare view, issuer inspector, the launcher's loan list): Loan Name, else Loan Type. |
| C4 | Names: `Base Rate Index` is Base Rate; `Private / Public` is Public/Private; `Issue Px` is OID; `Bucket / Filter` is Bucket. |
| C5 | New row columns: Loan Name, Sponsor, Domiciled (text), Issue Date (date), Peer 3Y DM and DM vs Peer (header `DM vs Peer (bp)`; numbers, bps), Peer Basis and RV Signal (text). New index column: Members (needed by C6). Market, Mid Px, Bid-Ask (pts), Yrs to Mat, Px vs Issue, and the index YTW and Spread stay unread. |
| C6 | Index rows. A row with nothing but its name (every other cell blank or a dash) is dropped. A row with Members 0 is dropped and named in a notice. A row with figures and no Index ID is kept as today. |
| C7 | Currency. A `Loans` sheet's Currency column is read as written. Where every read sheet lacks the column the existing notice stands, word for word; otherwise each sheet that lacks it gets a notice naming it. A loan whose Currency is blank or a dash is USD, named in one bounded notice (D1072, from D1056). Rows stating another currency keep it and are named in one bounded notice. Nothing is converted. |
| C8 | Withdrawn (D1073). The peer selector's base-rate test is not changed: no run uses the selector, and the change would amend the owner-approved D377. Decide it when the selector is wired to a run. |
| C9 | Coverage. The four desk columns and four descriptive ones become Coverage fields, drawn as written. The desk four are labelled as the desk sheet's, with column help, registered and shown for Instruments mode only, stripped from Issuers-mode replies on the server, refused in an Issuers-mode filter, sort or export, and are never an operand of a benchmark, a computed figure, a recommendation, a portfolio proposal or the history pinned for a run. A filter on a desk column as written is display selection and is allowed in Instruments mode; an alert level on one is refused. |
| C10 | Runs. The page text a run's modules read leaves out, for a `Loans` book, the four desk columns of `Loans`, every `Loans` column to the right of RV Signal (D1071: their content is unseen) and everything on `Index & Sector RV` below its Index Statistics table, with one plain line saying so. A cell comment anchored on a left-out cell is left out too. Any other workbook's text is byte-identical. The workbook, receipt and refresh are untouched. |

Where the code showed a ruling as drafted would not hold, it was changed; spec section 8 lists each change and the code line behind it (C1 blank half, C3 name consumers, C5 Members, C7 notice text, C9 Instruments mode, the server strip and the comparison guard, C10 module placement, table end and comments).

## 3. What each amends

| Earlier text | Amended to | Unchanged |
|---|---|---|
| `2026-12-07-last-items.md` D356 and spec §2.1 R3 (required `Loans` headers include Rating) | Rating, or the pair of C1 | Every other required header; the header search; D382's refusal of the two-tab layout |
| Spec §2.1 R10 (a `loans` row with a Loan Type is a loan) | Every `Loans` row is a loan (C3) | The legacy issuer tab's Loan Type rule |
| D401 ("There is no currency column and no base-rate table") | A Currency column, where present, is read as written; the book is still ruled USD (D1056) and a sheet without the column still gets USD (C7) | No conversion; D400 (B2 is a label only) |
| `2026-12-05-coverage-workbench-and-rv-book.md` §3.1 and the `AGENTS.md` sixth exception | The `Loans` layout gains the columns of C4 and C5; the desk's own relative-value columns are drawn on Coverage as written, labelled as the desk's and never an operand; they are left out of every run's module-readable text (D1055); a `Loans` Currency column is read as written (C7), amending §3.1's "every `Loans` row is in US dollars" | Every §1 calculation; exact matching; the Group table is still not read |

`AGENTS.md` is at its 200-line cap. The sixth exception is edited in place, with no new line: after "`Loans` + `Index & Sector RV` (`loans_v3`)" insert "(columns as amended by `docs/rulings/2026-12-14-rv-sheet-update.md`: the desk sheet's own Peer 3Y DM, Peer Basis, DM vs Peer and RV Signal are drawn as written, labelled as the desk's, never an operand, and left out of every run's module-readable text)".

`docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` gains one dated line: "Amended 2026-12-14 by `2026-12-14-rv-sheet-update.md`: §3.1 `Loans` columns and the desk's own relative-value columns."

## 4. One pull request (owner, 2026-12-14)

"Merge into one PR." The four slices of the plan land as one pull request, EricMG13/credit-os2#740, not four. It is over the 800-line limit on that instruction. Each slice kept its own branch, task review and fix rounds; the branch-level checks and the PR review set run once, on the combined change. D1097: the run moves to the current `main` whenever `main` moves, with the same spec, plan, models, worker limit and deadline.

## 5. Amended after the PR reviews (coordinator, 2026-12-14)

- **Run text (C10, spec T2).** The desk header row is the one of the first 50 with the most desk headers, not the first with any; a unit after a header is tolerated; everything from the leftmost desk header rightwards is left out. Before, a stray `RV Signal` label or a renamed header could let desk figures reach a run. A header below row 50 is still not found.
- **Currency notices (C7, spec V9).** Each cell is quoted to 20 characters. V9 also settles two older Coverage expectations: a `Loans` row with a blank Currency is exported and filtered as USD.
- **Percent cells.** A percent-formatted Peer 3Y DM or DM vs Peer is kept as its text, not read as a number, as Mid 3Y DM already was.
- **Ratings.** A rating whose every half is a dash or an error token supplies no index rating on the Library page, in any layout.
- **Older Coverage reply (C9).** `/connected/coverage` is keyed by issuer, so its `rv` leaves out the desk four too.
- **Issuer details.** 3Y DM and YTM are rounded for display as on the Coverage grid (the third exception in `AGENTS.md`); the stored value is the cell's hover title. The Tranches table's cells have 10px side padding, so loan names stay on one line.

## 6. Out of scope

Launcher prefill of sponsor and domicile; per-run and scheduled refresh (B3, B4); the CP-3 field guide (`CP-3_SCHEMA_REFERENCE.md`, method text, its own change); conversion of currencies; Coverage colouring of CHEAP and RICH.
