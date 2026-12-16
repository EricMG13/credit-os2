## Answer key (D1013, draft, NOT APPROVED)

A reviewer that builds nothing (`mx-precise`) drafted this key by hand from spec revision 9 (section 14 row "3", sections 4, 5, 6.1, 6.2 and the signed-claims rules under section 14) and from the plan decisions below. No code was read. The implementer does not edit this key. It stays unapproved until the owner approves it (OI-2); under D1214 the buildable-now tasks are built against it, accepting rework. Refusal codes and the change kind `revised` are names this key sets; the plan uses them as written.

Fixtures. Issuers: Example P `id:p`, Example Q `id:q`, Example R `id:r`, example S `id:s` (lower case on purpose), Example T `id:t`, and two issuers both named Example U, keys `id:u1` and `id:u2`. Analysts: A, B, C, D. Reference quarter 2026-Q3 means periods ending 1 July to 30 September 2026.
Criteria: C1 = (net leverage, `x`, lower first) and C2 = (interest cover, `x`, higher first). A claim is written (status, issuer key, metric, unit, period end, value).
Claims: P1 = (sourced, id:p, net leverage, x, 2026-09-30, `5.1x`). R1 = (recomputed, id:r, net leverage, x, 2026-09-30, `4.0x`). P2 = (sourced, id:p, interest cover, x, 2026-09-30, `2.3x`).
Topic `sector:Communications`. Inputs are (id, kind, author, grade, committed 2026-10-01, state, label): 5 Rec A MW 09:00 replaced public; 7 Rec A Modest UW 10:00 published public; 8 Rec C Strong OW 11:00 published public; 9 Rec B Modest OW 11:00 published public; 10 Rec D Strong UW 12:00 published private; 12 Note C 12:30 published public; 13 Research A 13:00 published public; 14 Note B 14:00 withdrawn by B with a reason, public; 15 Note C 15:00 published private.

### Task 2, theme sheet (`iq/theme_sheet.py`)

| # | Given | Expected |
| :--- | :--- | :--- |
| T2-1 | D683: theme {P, Q}, criteria [C1], claims [P1]. Q has no net leverage claim | P is comparable. Q is listed apart as unranked, with reason C1 "no checked figure". Ordering [P] is accepted: the ranked rows are [P, with claim P1 drawn as `5.1x` exactly as written] and Q is unranked. [P, Q] is refused `order_has_unranked`. [] is refused `order_missing_comparable` |
| T2-2 | As T2-1, but Q's only C1 claim is (accepted, id:q, net leverage, x, 2026-09-30, `5.0x`) | Q unranked, C1 "accepted, not checked" |
| T2-3 | As T2-1, but Q's only C1 claim has status unresolved (otherwise like T2-2) | Q unranked, C1 "unresolved" |
| T2-4 | As T2-1, but Q's only C1 claim is sourced with period ended 2026-06-30 | Q unranked, C1 "period not in the reference quarter" |
| T2-5 | As T2-1, but Q's only C1 claim is sourced, 2026-09-30, unit `%` | Q unranked, C1 "unit differs" |
| T2-6 | Theme {P, Q}, criteria [C1, C2], claims P1, P2 and (sourced, id:q, net leverage, x, 2026-09-30, `5.4x`). Q has no interest cover claim | P comparable. Q unranked with exactly one reason: C2 "no checked figure". No reason for C1 |
| T2-7 | Theme {P, Q}, [C1]. Q has the accepted claim of T2-2 and also (sourced, id:q, net leverage, x, 2026-09-30, `5.4x`) | Q is comparable, because one qualifying claim is enough. If Q is ranked, its row carries the sourced `5.4x` claim |
| T2-8 | Theme {P, R}, [C1], claims P1 and R1 | Both comparable. A recomputed claim counts |
| T2-9 | Theme {Q, R}, [C1], claims: R1, plus a sourced net leverage `5.1x` claim for 2026-09-30 with issuer key `id:p`, offered as Q's evidence | R comparable. Q unranked, C1 "no checked figure". A claim for another issuer's key does not count |
| T2-10 | As T2-8 (P `5.1x`, R `4.0x`, lower first). Ordering [P, R]; then ordering [R, P] | Both are accepted. They are drawn P then R, and R then P, in the analyst's order. Neither result carries a rank number or a score, and neither marks the order against the values |
| T2-11 | As T2-8, ordering [P, R, P] | Refused `order_repeats` |
| T2-12 | Theme {P, Example T id:t, example S id:s, Example U id:u2, Example U id:u1}, [C1], claims [P1] | Unranked, in this order: example S (id:s), Example T (id:t), Example U (id:u1), Example U (id:u2). Sorted by case-folded name, then by key |
| T2-13 | Criteria [] | Refused `no_criteria` |
| T2-14 | Criteria [C1, (net leverage, x, higher first)]; then criteria [C1, (net leverage, %, lower first)] | The first is refused `repeated_criterion`. The second is accepted (a different unit) |

### Task 3, topic page (`iq/topic_page.py`)

| # | Given | Expected |
| :--- | :--- | :--- |
| T3-1 | Viewer A, own_view_written false | Cards are [7 (A, Modest UW, 10:00)] only. Card 7 has no leader mark and no Agrees or Differs, because either would show the folded leader's direction. Folded count is 2. No author, grade, date, text, leader or Agrees/Differs of 8 or 9 appears anywhere in the result |
| T3-2 | Viewer A, own_view_written false | Timeline is [14 (withdrawn form), 13, 12], the same as with own_view_written true. Notes and Research are never folded |
| T3-3 | Viewer B, own_view_written false | Cards [9]. Folded count 2 (7 and 8) |
| T3-4 | Viewer A, own_view_written true | Cards in this order: 9 (B, Modest OW) leads, because of the 11:00 tie and the higher id; 8 (C, Strong OW) "Agrees"; 7 (A, Modest UW) "Differs" |
| T3-5 | Any viewer, folded or not | 5 (replaced) is in no card and adds to no count |
| T3-6 | Viewers A, B and D, folded or not | 10 and 15 (private label) appear in no card, timeline entry or leader. Every count equals its value with 10 and 15 removed |
| T3-7 | Timeline entry for 14 | Author B, committed 14:00, withdrawn by B, the withdrawal date, the reason. No text field |
| T3-8 | Direction pairs | Leader Strong UW: Modest UW gets "Agrees", MW gets "Differs", Modest OW gets "Differs". Leader MW: MW gets "Agrees", Strong OW gets "Differs". Leader Modest OW: Strong OW gets "Agrees" |
| T3-9 | 9 withdrawn. Viewer A unfolded, then viewer A folded | Unfolded: 8 leads and 7 gets "Differs"; 9 is not a card. Folded: cards [7], folded count 1 |
| T3-10 | A sector topic that holds only 12 and 13 | No cards, no leader, folded count 0, timeline [13, 12] |
| T3-11 | Topic kinds | `sector:Communications` and `industry:Telecommunications` are accepted. `market:rv-17` is refused `market_topics_disabled` while MARKET_TOPICS_ENABLED is False. Issuer topic `id:p` is refused `not_a_topic_page` |

### Task 4, input changes (`iq/input_changes.py`, L2)

Each case below is (id, state at signing, label at signing, rev at signing, current state, current rev).

| # | Given | Expected |
| :--- | :--- | :--- |
| T4-1 | (21, published, public, 1, withdrawn, 2) | One item {21, "withdrawn"}, with no text of 21 |
| T4-2 | (22, published, public, 1, replaced, 2) | One item {22, "replaced"} |
| T4-3 | (23, published, public, 1, published, 1) | No item |
| T4-4 | (24, published, private, 1, withdrawn, 2) | No item |
| T4-5 | (25, replaced, public, 2, withdrawn, 3) | No item (not published at signing) |
| T4-6 | (26, published, public, 1, published, 2) | One item {26, "revised"}. The key's decision: "state or rev differs". Flagged under OI-3 |
| T4-7 | A sheet citing 21 to 26 in that order | Exactly [{21, withdrawn}, {22, replaced}, {26, revised}], in citation order (the key's decision) |

### Task 5, topic keys and expansion (`iq/topic_keys.py`, D697)

| # | Given | Expected |
| :--- | :--- | :--- |
| T5-1 | RV row classified `bloomberg_industry`, Industry `Telecommunications`, Sector `Communications` | Keys `sector:Communications` and `industry:Telecommunications` |
| T5-2 | As T5-1 with Industry `Oil, Gas & Coal` | `industry:Oil, Gas & Coal`, text exactly as written, case kept |
| T5-3 | Two `bloomberg_industry` rows, both with Sector `Communications` | The catalogue holds `sector:Communications` once |
| T5-4 | One row classified by BICS, one by the admin sector-tab mapping | Neither row gives a sector or industry key |
| T5-5 | Key `market:rv-17` while the flag is off | Refused `market_topics_disabled` |
| T5-6 | Picks: [issuer id:p, watchlist W1 = (id:q, id:p), sector:Communications with members (id:r, id:q)], all public | [id:p, id:q, id:r], public |
| T5-7 | Picks: [industry:Telecommunications with members (id:r, id:q), issuer id:p, issuer id:r] | [id:r, id:q, id:p] |
| T5-8 | T5-6 plus issuer id:s marked private at the end; then the same picks with id:s first | [id:p, id:q, id:r, id:s], private; then [id:s, id:p, id:q, id:r], private |
| T5-9 | Picks that include market:rv-17 while the flag is off | Refused `market_topics_disabled` |

Choices this key makes that the spec does not state (each to be confirmed under OI-3): the viewer's own card shows no Agrees, Differs or leader mark while folded (T3-1); private rows stay hidden even from their own author (T3-6); an issuer topic is refused on the topic page (T3-11); a rev change with the same state gives `revised`, and items come in citation order (T4-6, T4-7); all refusal code names. Left open on purpose: which reason wins when one claim fails a criterion in several ways at once, and a timeline tie on `committed_at` (plan decisions settle them, not the key).
