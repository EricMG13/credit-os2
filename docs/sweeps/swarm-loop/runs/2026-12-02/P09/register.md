# P09-delivery register

Columns: id | kind | lens | severity | title | location | reproducer, output sha256 | tree | status | owned paths | existing ids | dependency or decision | fix commit | checks

| id | kind | lens | severity | title | location | reproducer, output sha256 | tree | status | owned paths | existing ids | dependency or decision | fix commit | checks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P09-B01 | baseline | Execute | Info | `test_remove_folder_handles_symlinks_files_and_propagates_errors` fails as root: chmod 0o555 does not block root | tests/test_update_library.py:1150 | section own batch at base | 930f567 | platform-only | - | - | container runs as uid 0 | - | own batch exit 1 |
| P09-B02 | baseline | Execute | Info | `test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` fails as root: chmod 0o555 does not block root | tests/test_update_library.py:1205 | section own batch at base | 930f567 | platform-only | - | - | container runs as uid 0 | - | own batch exit 1 |
| P09-B03 | baseline | Execute | Info | two `test_credit_os_chips.py` permission tests skip as root (310, 425) | tests/test_credit_os_chips.py:310 | section own batch at base | 930f567 | platform-only | - | - | container runs as uid 0 | - | skipped |
