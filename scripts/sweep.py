"""Run one replication of the full sweep and append CSV rows to results/raw/rep<N>.csv.

Usage: python3 scripts/sweep.py --rep 0 --seed-offset 0 --trials 400 --out results/raw/rep0.csv
"""

import argparse
import csv
import random
import sys
import time

from sim import ALPHA, cell, peeking_fpr

BASE_RATES = [0.005, 0.02, 0.08]  # 0.5%, 2%, 8%
LIFTS = [0.0, 0.011, 0.033, 0.10]  # relative lift: 0%, 1.1%, 3.3%, 10%
SESSIONS = [
    1000,
    2200,
    4600,
    10000,
    22000,
    46000,
    100000,
    220000,
    460000,
    1000000,
    2200000,
    4600000,
    10000000,
]

CSV_FIELDS = [
    "rep",
    "seed",
    "base_rate",
    "lift",
    "n_per_arm",
    "trials",
    "power",
    "n_sig",
    "mean_sig_lift",
    "exaggeration_ratio",
]


def hb_tick_noop():
    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rep", type=int, required=True)
    ap.add_argument("--seed-offset", type=int, required=True)
    ap.add_argument("--trials", type=int, default=400)
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--hb-tick-cmd",
        default=None,
        help="shell command to run after each cell, for heartbeat ticks",
    )
    args = ap.parse_args()

    rows = []
    for base_rate in BASE_RATES:
        for lift in LIFTS:
            seed = 1000 * args.seed_offset + int(base_rate * 100000) + int(lift * 1000)
            for n in SESSIONS:
                rng = random.Random(seed + n)
                t0 = time.time()
                res = cell(rng, base_rate, lift, n, args.trials, alpha=ALPHA)
                rows.append(
                    {
                        "rep": args.rep,
                        "seed": seed + n,
                        "base_rate": base_rate,
                        "lift": lift,
                        "n_per_arm": n,
                        "trials": args.trials,
                        "power": res["power"],
                        "n_sig": res["n_sig"],
                        "mean_sig_lift": res["mean_sig_lift"]
                        if res["mean_sig_lift"] is not None
                        else "",
                        "exaggeration_ratio": res["exaggeration_ratio"]
                        if res["exaggeration_ratio"] is not None
                        else "",
                    }
                )
                sys.stderr.write(
                    f"[rep{args.rep}] base={base_rate} lift={lift} n={n} power={res['power']:.3f} ({time.time() - t0:.1f}s)\n"
                )
                sys.stderr.flush()

    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)

    # Peeking arm: FPR under daily-peek-and-stop at lift=0, at a mid traffic level
    # representative of a real test (100k sessions/arm), compared to the fixed-horizon
    # FPR at the same n (already in rows above).
    peek_seed = 9000 + args.seed_offset
    peek_rng = random.Random(peek_seed)
    peek_n = 100000
    fpr_peek = peeking_fpr(
        peek_rng, 0.02, peek_n, args.trials, n_checks=14, alpha=ALPHA
    )
    peek_out = args.out.replace(".csv", "-peeking.csv")
    with open(peek_out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["rep", "base_rate", "n_per_arm", "n_checks", "alpha", "fpr_peeking"]
        )
        w.writerow([args.rep, 0.02, peek_n, 14, ALPHA, fpr_peek])
    sys.stderr.write(
        f"[rep{args.rep}] peeking FPR (n_checks=14, n={peek_n}) = {fpr_peek:.4f}\n"
    )


if __name__ == "__main__":
    main()
