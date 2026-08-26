#!/bin/bash
# Progress heartbeat for benchmark sweeps.
#
# Sourced by scripts/run.sh:
#
#   . scripts/heartbeat.sh
#   hb_init 12                 # total cells this run
#   hb_cell "pg/1kb/rep1"      # start a cell
#   hb_tick                    # inside anything that can run for minutes
#   hb_done "pg/1kb/rep1" ok   # ok | skip | fail
#   hb_finish
#
# Checked by a supervisor:
#
#   scripts/heartbeat.sh status [dir]   # 0 ok | 2 stalled | 3 no run | 4 finished-incomplete
#   scripts/heartbeat.sh watch  [dir]   # blocks until finished or stalled, same exit codes
#
# WHY: a wedged run and a finished run are indistinguishable from process
# liveness or a log tail. One sweep here hung 88 minutes on a `docker compose
# exec` with no timeout and only a human asking "what's the status?" found it.
# So the run asserts progress, and the check can fail.
#
# The stall threshold is DERIVED, never guessed: 3x the longest cell this run
# has actually completed, floored at 300s. A sweep of legitimate 90s cells is
# not declared dead at 120s; a sweep of 2s cells does not get an hour of rope.

HB_DIR="${HB_DIR:-results}"
HB_FILE="$HB_DIR/.progress"
HB_FLOOR="${HB_FLOOR:-300}"

_hb_now() { date +%s; }

_hb_get() { # _hb_get <key> [file]
	sed -n "s/^$1=//p" "${2:-$HB_FILE}" 2>/dev/null | tail -1
}

_hb_set() { # _hb_set <key> <value> — atomic rewrite, never edited in place
	local key="$1" val="$2" tmp
	tmp="$(mktemp "${HB_FILE}.XXXXXX")"
	grep -v "^${key}=" "$HB_FILE" 2>/dev/null >"$tmp"
	printf '%s=%s\n' "$key" "$val" >>"$tmp"
	mv "$tmp" "$HB_FILE"
}

_hb_log() { # timestamped, always carries cell i/total and an ETA once 3 cells land
	local total measured started elapsed eta=""
	total="$(_hb_get total)"
	measured="$(_hb_get measured)"
	started="$(_hb_get started)"
	if [ "${measured:-0}" -ge 3 ] && [ -n "$started" ] && [ "${total:-0}" -gt 0 ]; then
		elapsed=$(($(_hb_now) - started))
		eta=" eta=$((elapsed * (total - measured) / measured))s"
	fi
	printf '[%s] cell %s/%s%s  %s\n' \
		"$(date +%H:%M:%S)" "${measured:-0}" "${total:-?}" "$eta" "$*"
}

hb_init() { # hb_init <total-cells>
	mkdir -p "$HB_DIR"
	: >"$HB_FILE"
	{
		printf 'total=%s\n' "$1"
		printf 'measured=0\nfailed=0\nskipped=0\n'
		printf 'started=%s\nupdated=%s\n' "$(_hb_now)" "$(_hb_now)"
		printf 'longest=0\nstate=running\ncell=\ncell_started=0\n'
	} >>"$HB_FILE"
	_hb_log "run started"
}

hb_cell() { # hb_cell <name>
	_hb_set cell "$1"
	_hb_set cell_started "$(_hb_now)"
	_hb_set updated "$(_hb_now)"
	_hb_log "start $1"
}

hb_tick() {
	_hb_set updated "$(_hb_now)"
}

hb_done() { # hb_done <name> ok|skip|fail
	local name="$1" outcome="${2:-ok}" start dur longest
	start="$(_hb_get cell_started)"
	dur=$(($(_hb_now) - ${start:-0}))
	longest="$(_hb_get longest)"
	[ "$dur" -gt "${longest:-0}" ] && _hb_set longest "$dur"
	case "$outcome" in
	ok) _hb_set measured "$(($(_hb_get measured) + 1))" ;;
	skip) _hb_set skipped "$(($(_hb_get skipped) + 1))" ;;
	*) _hb_set failed "$(($(_hb_get failed) + 1))" ;;
	esac
	_hb_set updated "$(_hb_now)"
	_hb_set cell ""
	_hb_log "done $name $outcome ${dur}s"
}

hb_finish() {
	_hb_set state finished
	_hb_set updated "$(_hb_now)"
	_hb_log "run finished"
}

_hb_threshold() { # 3x longest completed cell, floored
	local longest
	longest="$(_hb_get longest "$1")"
	local t=$((${longest:-0} * 3))
	[ "$t" -lt "$HB_FLOOR" ] && t="$HB_FLOOR"
	printf '%s' "$t"
}

hb_status() { # hb_status [dir] -> 0 ok | 2 stalled | 3 no run | 4 finished-incomplete
	local dir="${1:-$HB_DIR}" f="${1:-$HB_DIR}/.progress"
	if [ ! -f "$f" ]; then
		echo "no run: $f absent"
		return 3
	fi
	local total measured failed skipped state updated cell age thr load
	total="$(_hb_get total "$f")"
	measured="$(_hb_get measured "$f")"
	failed="$(_hb_get failed "$f")"
	skipped="$(_hb_get skipped "$f")"
	state="$(_hb_get state "$f")"
	updated="$(_hb_get updated "$f")"
	cell="$(_hb_get cell "$f")"
	age=$(($(_hb_now) - ${updated:-0}))
	thr="$(_hb_threshold "$f")"
	# separates dead from slow: is anything actually generating load right now?
	if pgrep -f 'k6|jmeter|vegeta|wrk' >/dev/null 2>&1; then load=live; else load=none; fi

	if [ "$state" = finished ]; then
		if [ "${measured:-0}" -eq "${total:-0}" ] && [ "${failed:-0}" -eq 0 ]; then
			echo "finished ok: $measured/$total measured, 0 failed"
			return 0
		fi
		echo "finished INCOMPLETE: $measured/$total measured, ${failed:-0} failed, ${skipped:-0} skipped"
		return 4
	fi
	if [ "$age" -gt "$thr" ]; then
		echo "STALLED: no progress ${age}s (threshold ${thr}s), cell='${cell}', loadgen=$load, $measured/$total"
		return 2
	fi
	echo "running: $measured/$total measured, ${failed:-0} failed, cell='${cell}', last update ${age}s ago, loadgen=$load"
	return 0
}

hb_watch() { # blocks; compares counters between polls, not timestamps
	local dir="${1:-$HB_DIR}" prev="" out rc
	while :; do
		out="$(hb_status "$dir")"
		rc=$?
		[ "$out" != "$prev" ] && {
			echo "$out"
			prev="$out"
		}
		[ "$rc" -ne 0 ] && return "$rc"
		sleep "${HB_POLL:-20}"
	done
}

# Executed directly rather than sourced: act as the supervisor CLI.
case "${1:-}" in
status)
	shift
	hb_status "$@"
	exit $?
	;;
watch)
	shift
	hb_watch "$@"
	exit $?
	;;
esac
