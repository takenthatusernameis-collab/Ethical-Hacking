#!/usr/bin/env bash
# Run every oracle_verify_*.py with a per-script timeout and print a pass/fail summary.
# Exits 0 only if all scripts pass; non-zero otherwise.
set -u
cd "$(dirname "$0")/.."
TIMEOUT="${TIMEOUT:-300}"
PARALLEL="${PARALLEL:-4}"
TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT
scripts_list=($(ls oracle_verify_*.py))
fail=0
run_one() {
  local f="$1"
  if timeout "$TIMEOUT" python3 "$f" >/dev/null 2>&1; then
    echo "0 $f" > "$TMPDIR/$f.out"
  else
    echo "$? $f" > "$TMPDIR/$f.out"
    echo "FAIL: $f" >&2
  fi
}
export -f run_one
export TIMEOUT TMPDIR
printf '%s\n' "${scripts_list[@]}" | xargs -P "$PARALLEL" -I{} bash -c 'run_one "$@"' _ {}
echo "=== SUMMARY ==="
for f in "${scripts_list[@]}"; do
  cat "$TMPDIR/$f.out"
done | sort
echo "SWEEP_DONE"
bad=$(grep -v '^0 ' "$TMPDIR"/*.out 2>/dev/null | wc -l)
if [ "$bad" -gt 0 ]; then
  exit 1
fi
exit 0
