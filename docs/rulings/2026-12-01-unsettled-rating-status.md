# A rating status that names a past action is not read as current

by: user
date: 2026-12-01

A decision record for the rating register on the Ratings & triggers page. It changes presentation
only: no handoff, prompt, method, check, stored value or Python output changes, and no provider is
called.

The owner answered "Approved" to using the three-state "Not read as current" rule. It replaces an
attempt to decide from a status's clauses whether a past word was about the rating or about its
outlook or watch.

## What is decided

The state is read from the written `Status` cell with `*` and backticks removed. Case is ignored.

- **Past:** the status starts with the whole word `superseded`, `withdrawn`, `replaced` or
  `historical`. This is the pattern of the backend's `_PAST_RATING`. The row is drawn under "Other
  rating records".
- **Unsettled:** not past, and a word anywhere in the status begins `supersed`, `withdraw`,
  `withdrew`, `replac`, `histor`, `prior`, `previous` or `former`, or the status says `no longer`.
  The row stays in its agency column with its written status, and the line "Not read as current"
  above the status. The column does not also state that its rating is missing. The page does not
  decide what the past word is about, so `Current; outlook withdrawn` and `Rating withdrawn` are
  both unsettled.
- **Current:** any other status, an empty one included.

A status holding `secondary`, `unverified` or `unresolved`, and a row whose agency is combined or
not stated, are drawn under "Other rating records" as before, whatever the state.

This record covers the rating register's drawing. The backend still treats every status that is not
past as a current rating scope.

Answer key: `web/src/pages/connected/report/leads/ratingRegister.history.test.tsx`.
