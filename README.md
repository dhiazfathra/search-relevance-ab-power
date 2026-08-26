# search-relevance-ab-power

How many sessions a search-ranking A/B test needs before a 1.1% relative CVR
lift is detectable, and what fraction of shipped "wins" at realistic traffic
are noise.

Simulation only, no infrastructure. Pinned runtime: Python 3.13 (any 3.12+
works, since the sim uses `random.binomialvariate`, added in 3.12). Fixed,
committed seeds.

## What it measures

A two-sided two-proportion z-test (pooled variance, alpha=0.05) run over a
sweep of:

- base conversion rate: 0.5%, 2%, 8%
- relative lift: 0% (control), 1.1%, 3.3%, 10%
- sessions per arm: log-spaced, 1,000 to 10,000,000
- 5,000 independent trials per cell, 3 replications with different seed
  offsets

Per cell: empirical power, the false-positive rate at lift=0 (gated against
alpha, see below), and the exaggeration ratio (mean observed lift among
significant results, divided by the true lift). It also runs a
peek-and-stop sequential arm: checking the test daily and stopping at first
significance, compared against the fixed-horizon false-positive rate at the
same sample size.

## The control gate

A lift=0 cell whose false-positive rate is not close to alpha invalidates
every other cell in the sweep, so `scripts/gate.py check` asserts every
lift=0 cell in a run lands inside a declared 4-sigma band around alpha=0.05,
and `make bench` fails loudly if it does not.

`scripts/gate.py selftest` proves the gate actually discriminates: it runs
the checker against a correct simulator (must pass) and against a
deliberately biased one (treatment drawn with an extra +30% of the base
rate injected even at lift=0), then confirms the checker refuses it.
"It would have caught it" is not evidence; this is the evidence.

## Run it

```bash
make bench          # runs the 3-replication sweep inside the shared
                     # benchlock, gates each rep's control, writes
                     # results/summary.md, prints a plain summary
make gate-selftest   # proves the control gate fires in both directions
```

`TRIALS` and `REPS` env vars override the defaults (5000 trials/cell, 3
reps) if you want a faster or deeper run.

Raw per-replication CSVs live in `results/raw/`, committed. The aggregate
table is `results/summary.md`.

## Concurrency

This sweep is CPU-bound, same as a load generator. On a shared machine it
takes `/tmp/expbrief/benchlock.sh` (a FIFO-fair mutex) before each
replication and releases it immediately after, so it does not starve other
concurrently-running benchmarks. See `scripts/run.sh`.

## Layout

```
scripts/sim.py       core: z-test, one A/B trial, one sweep cell, peeking arm
scripts/sweep.py     drives one replication over the full (base, lift, n) grid
scripts/gate.py      the control gate + its own self-test
scripts/analyze.py   aggregates replications into results/summary.md
scripts/run.sh        orchestration: benchlock, heartbeat, per-rep gating
scripts/heartbeat.sh  progress reporting, sourced by run.sh
```
