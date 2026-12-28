#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    printf '%s\n' 'Usage: make_fixture_repo.sh EMPTY_DIRECTORY' >&2
    exit 2
fi
case "$1" in
    /*) fixture_dir=$1 ;;
    *) fixture_dir=$PWD/$1 ;;
esac
if [ ! -d "$fixture_dir" ]; then
    printf '%s\n' 'The fixture directory must exist.' >&2
    exit 2
fi
entries=$(ls -Aq "$fixture_dir")
if [ -n "$entries" ]; then
    printf '%s\n' 'The fixture directory must exist and be empty.' >&2
    exit 2
fi
cd "$fixture_dir"

unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_NAMESPACE
unset GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_CONFIG GIT_CONFIG_PARAMETERS
unset GIT_DEFAULT_HASH GIT_DEFAULT_REF_FORMAT
export LC_ALL=C GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_COUNT=0
export GIT_AUTHOR_NAME='T3 Fixture Author' GIT_AUTHOR_EMAIL='t3-author@example.invalid'
export GIT_COMMITTER_NAME='T3 Fixture Committer' GIT_COMMITTER_EMAIL='t3-committer@example.invalid'

dated_git() {
    stamp="2001-01-01T00:00:$1+00:00"
    shift
    GIT_AUTHOR_DATE=$stamp GIT_COMMITTER_DATE=$stamp git "$@"
}

git init -q --initial-branch=main --object-format=sha1 --template=
printf '%s\n' '## Fixture ledger' '' \
    '- Base: agent=mx-feature model=sonnet fix-rounds=0 gates-first-pass=y' > VERIFICATION.md
git add VERIFICATION.md
dated_git 01 commit -qm 'Record the base task'

git switch -qc side
printf '%s\n' '- Side-only: agent=mx-scaffold model=haiku fix-rounds=1 gates-first-pass=n' >> VERIFICATION.md
git add VERIFICATION.md
dated_git 02 commit -qm 'Record a side-branch task'
git tag side-target
dated_git 03 revert --no-edit side-target >/dev/null
git tag side-revert
git switch -q main
dated_git 04 merge --no-ff -qm 'Merge the side branch' side
git tag older

absent=ffffffffffffffffffffffffffffffffffffffff
if git cat-file -e "$absent" 2>/dev/null; then
    printf '%s\n' 'The unresolved-target fixture object already exists.' >&2
    exit 1
fi
printf '%s\n' '- Newer: agent=mx-feature model=sonnet fix-rounds=1 gates-first-pass=y' >> VERIFICATION.md
git add VERIFICATION.md
dated_git 05 commit -qm 'Record the newer task' -m "This reverts commit $absent."
git tag unresolved
git tag newer

git switch -qc x newer
printf '%s\n' '- X: agent=mx-feature model=sonnet fix-rounds=2 gates-first-pass=n' >> VERIFICATION.md
git add VERIFICATION.md
dated_git 06 commit -qm 'Record the X task'
printf '%s\n' 'temporary X change' > x.txt
git add x.txt
dated_git 07 commit -qm 'Add a temporary X file'
git tag x-target
dated_git 08 revert --no-edit x-target >/dev/null
git tag x-revert

git switch -qc y newer
printf '%s\n' '- Y: agent=mx-scaffold model=haiku fix-rounds=0 gates-first-pass=y' >> VERIFICATION.md
git add VERIFICATION.md
dated_git 09 commit -qm 'Record the Y task'
printf '%s\n' 'temporary Y change' > y.txt
git add y.txt
dated_git 10 commit -qm 'Add a temporary Y file'
git tag y-target
dated_git 11 revert --no-edit y-target >/dev/null
git tag y-revert

git switch -q main
