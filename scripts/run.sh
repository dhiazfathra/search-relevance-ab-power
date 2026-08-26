#!/bin/bash
# Runs the full sweep: 3 replications (different seed offsets), each inside the
# shared benchlock (this simulation saturates CPU like a load generator, and other
# experiments on this machine are measuring latency concurrently).
set -euo pipefail
cd "$(dirname "$0")/.."

BENCHLOCK=/tmp/expbrief/benchlock.sh
OWNER=abpower
TRIALS="${TRIALS:-400}"
REPS="${REPS:-3}"

mkdir -p results/raw
. scripts/heartbeat.sh
export BENCHLOCK_HB=results/.progress

hb_init "$REPS"

LOCK_HELD=0
release_lock() {
	if [ "$LOCK_HELD" = "1" ]; then
		"$BENCHLOCK" release "$OWNER" || true
		LOCK_HELD=0
	fi
}
trap release_lock EXIT INT TERM

for rep in $(seq 0 $((REPS - 1))); do
	cell_name="rep${rep}"
	hb_cell "$cell_name"

	# Acquire before this cell; re-checked implicitly because acquire blocks until
	# we are the recorded owner, and we hold it for exactly this one cell.
	"$BENCHLOCK" acquire "$OWNER"
	LOCK_HELD=1

	out="results/raw/rep${rep}.csv"
	if python3 scripts/sweep.py --rep "$rep" --seed-offset "$rep" --trials "$TRIALS" --out "$out"; then
		hb_tick
		release_lock
		hb_done "$cell_name" ok
	else
		release_lock
		hb_done "$cell_name" fail
		echo "sweep rep $rep failed" >&2
		exit 1
	fi

	# Gate the control immediately per replication -- a failed gate on any rep
	# invalidates that rep's numbers before they ever reach the summary.
	python3 scripts/gate.py check "$out"
done

hb_finish
echo "all $REPS replications complete"
