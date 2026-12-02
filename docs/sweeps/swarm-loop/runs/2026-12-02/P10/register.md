# P10 register

| id | kind | lens | severity | title | location | reproducer, output sha256 | tree | status | owned paths | existing ids | dependency or decision | fix commit | checks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B-1 | baseline | Execute | Info | `test_remove_folder_handles_symlinks_files_and_propagates_errors` fails as root: chmod does not stop removal, no OSError | tests/test_update_library.py | baseline importer batch 2 | 930f567 | platform-only | no | - | runs as uid 0 in cloud | - | baseline |
| B-2 | baseline | Execute | Info | `test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` fails as root: staging cleanup does not fail, no log line | tests/test_update_library.py:1226 | baseline importer batch 2 | 930f567 | platform-only | no | - | runs as uid 0 in cloud | - | baseline |
