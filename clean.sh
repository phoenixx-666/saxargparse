#!/usr/bin/env bash
# clean.sh — remove build/test artifacts before assembling for PyPI.
#
#   ./clean.sh            remove artifacts, keep .venv
#   ./clean.sh --venv     also remove .venv/ venv/ env/
#   ./clean.sh --help     show usage
#
# Safe: only removes gitignored build/cache artifacts and known
# distribution output directories. Tracked source files are never
# touched.

set -u
cd "$(dirname "${BASH_SOURCE[0]}")"

# Confirm we're in the saxargparse repo — a misplaced invocation
# shouldn't delete unrelated directories.
if [ ! -f pyproject.toml ]; then
    echo "error: pyproject.toml not found — run this from the saxargparse repo" >&2
    exit 1
fi

remove_venv=0
for arg in "$@"; do
    case "$arg" in
        --venv) remove_venv=1 ;;
        -h|--help)
            cat <<'USAGE'
usage: clean.sh [--venv]

  Removes build/test artifacts:

    dist/ build/ site/ .pytest_cache/ .mypy_cache/ .ruff_cache/
    .tox/ .eggs/ htmlcov/ .coverage .coverage.* coverage.xml
    *.egg-info/  __pycache__/  *.pyc

  Options:

    --venv    Also remove .venv/ venv/ env/
    --help    Show this message
USAGE
            exit 0
            ;;
        *)
            echo "error: unknown argument: $arg" >&2
            echo "try: $0 --help" >&2
            exit 2
            ;;
    esac
done

removed=0

rm_tree() {
    if [ -e "$1" ]; then
        rm -rf "$1"
        echo "removed: $1"
        removed=$((removed + 1))
    fi
}

# ---- Top-level build and cache directories -------------------------------
for d in dist build site \
         .pytest_cache .mypy_cache .ruff_cache \
         .tox .eggs htmlcov; do
    rm_tree "$d"
done

if [ "$remove_venv" -eq 1 ]; then
    for d in .venv venv env; do
        rm_tree "$d"
    done
fi

# ---- egg-info anywhere ---------------------------------------------------
# src-layout puts it at src/<pkg>.egg-info; flat-layout puts it at root.
# A parent project with the package as a submodule could nest it deeper —
# find handles all cases.
while IFS= read -r -d '' eg; do
    rm_tree "$eg"
done < <(find . -type d -name '*.egg-info' \
    -not -path './.git/*' -not -path './.venv/*' -print0 2>/dev/null)

# ---- Coverage data -------------------------------------------------------
for f in .coverage .coverage.* coverage.xml; do
    if [ -f "$f" ]; then
        rm -f "$f"
        echo "removed: $f"
        removed=$((removed + 1))
    fi
done

# ---- Bytecode caches -----------------------------------------------------
while IFS= read -r -d '' pc; do
    rm -rf "$pc"
    removed=$((removed + 1))
done < <(find . -type d -name '__pycache__' \
    -not -path './.git/*' -not -path './.venv/*' -print0 2>/dev/null)

while IFS= read -r -d '' f; do
    rm -f "$f"
    removed=$((removed + 1))
done < <(find . -type f -name '*.pyc' \
    -not -path './.git/*' -not -path './.venv/*' -print0 2>/dev/null)

# ---- Summary -------------------------------------------------------------
if [ "$removed" -eq 0 ]; then
    echo "already clean"
else
    echo
    echo "removed $removed item(s) — ready to build"
    echo "next:  python -m build   (or: py -m build on Windows)"
fi
