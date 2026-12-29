#!/usr/bin/env bash
# Runs the dialog checks, two at a time, with the wxPython of NVDA 2026.3. Each must end with "ALL OK".
cd "$(dirname "$0")" || exit 1
export PYTHON="uv run -q --no-project --python 3.13 --with wxPython==4.2.4 --with polib --with configobj --with nh3 --with markdown python"
$PYTHON -c "import harness" || exit 1
check() {
	output=$(timeout 100 $PYTHON "$1" 2>&1)
	if [[ $(tail -n 1 <<<"$output") == "ALL OK" ]]; then echo "$1: OK"; else echo "$1: FAILED"; tail -n 15 <<<"$output"; fi
}
export -f check
printf '%s\0' check_*.py | xargs -0 -P 2 -I{} bash -c 'check {}'
