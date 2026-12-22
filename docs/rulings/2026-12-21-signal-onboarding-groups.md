# Signal onboarding groups

Managers can add a short description and choose whether an open group appears at sign-up or
automatically enrolls new accounts. Making a group members-only clears its sign-up mode in the
same write. Existing memberships are preserved.

Signed-in readers and managers can join groups visible to everyone and leave groups they can
see. Join is idempotent and respects the group member limit. Requests for hidden groups receive
404. Settings offers managers an account picker with a manual display-name fallback when the
directory is unavailable.

The starter action adds General Desk (automatic) and High Yield & Leveraged Loans, Investment
Grade, Distressed & Restructuring, and Macro & Rates (selectable). It keeps any existing group
with a matching name, regardless of case, and refuses the batch if it would exceed the group cap.

The registration host may list and enroll explicitly granted groups, including private ones.
Other selections must be open. Enrollment includes automatic groups and skips missing or full
groups. Accounts stays independent of Signal.
