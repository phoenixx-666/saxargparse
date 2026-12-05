#!/usr/bin/env bash
#
# run-examples.sh — run every file in examples/, report failures at the end.
#
# Usage:
#   ./run-examples.sh                  # run all
#   PYTHON=python3 ./run-examples.sh   # override interpreter
#
# Exit codes:
#   0  — all examples exited 0
#   1  — at least one example failed, or setup failed

set -u

# Resolve repo root no matter where the script was invoked from.
EXAMPLES_DIR="examples"
PYTHON="${PYTHON:-python}"

# -------- preconditions ---------------------------------------------------

if [ ! -d "$EXAMPLES_DIR" ]; then
    echo "error: no '$EXAMPLES_DIR' directory alongside the script" >&2
    exit 1
fi

if ! "$PYTHON" -c "import saxargparse" >/dev/null 2>&1; then
    echo "error: saxargparse is not importable with '$PYTHON'" >&2
    echo "       install it first:  pip install -e ." >&2
    exit 1
fi

# sort -V if available (numeric-aware); plain sort is fine too because
# examples are zero-padded (01_, 02_, ..., 32_).
if printf 'x\n' | sort -V >/dev/null 2>&1; then
    SORT_OPTS="-V"
else
    SORT_OPTS=""
fi

files=()
while IFS= read -r f; do
    files+=("$f")
done < <(ls "$EXAMPLES_DIR"/*.py 2>/dev/null | sort $SORT_OPTS)

if [ ${#files[@]} -eq 0 ]; then
    echo "error: no *.py files in $EXAMPLES_DIR" >&2
    exit 1
fi

# -------- colors (only when stdout is a tty) ------------------------------

if [ -t 1 ]; then
    RED=$'\033[1;31m'
    GREEN=$'\033[1;32m'
    DIM=$'\033[2m'
    RESET=$'\033[0m'
else
    RED='' GREEN='' DIM='' RESET=''
fi

# -------- run -------------------------------------------------------------

failed=()
total=${#files[@]}

for f in "${files[@]}"; do
    printf '%s=== %s ===%s\n' "$DIM" "$f" "$RESET"
    if "$PYTHON" "$f"; then
        :
    else
        failed+=("$f")
    fi
    echo
done

# -------- summary ---------------------------------------------------------

printf '%s──────────────────────────────────────────%s\n' "$DIM" "$RESET"

if [ ${#failed[@]} -eq 0 ]; then
    printf '%sAll %d examples passed.%s\n' "$GREEN" "$total" "$RESET"
    exit 0
fi

printf '%sFAILED (%d of %d):%s\n' \
    "$RED" "${#failed[@]}" "$total" "$RESET"
for f in "${failed[@]}"; do
    printf '  %s%s%s\n' "$RED" "$f" "$RESET"
done
exit 1
