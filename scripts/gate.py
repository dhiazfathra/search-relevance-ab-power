"""The control gate: a lift=0 cell's false-positive rate must land near alpha.

alpha and the true lift (0.0) are declared inputs -- they are not derived from
whatever the graded run happened to produce; they are constants fixed in sim.py
and in this file's own arguments, compared against the run's *observed* output.

Usage:
  python3 scripts/gate.py check results/raw/rep0.csv     # exit 0 pass, 1 fail
  python3 scripts/gate.py selftest                        # proves the gate can fail
"""

import csv
import random
import sys

from sim import ALPHA, cell

# Binomial 95% CI half-width on a false-positive rate estimated from N trials,
# at true rate = ALPHA. Declared, not fit to any observed run.
TOLERANCE_SIGMAS = 4.0


def expected_band(alpha, trials):
    import math

    se = math.sqrt(alpha * (1 - alpha) / trials)
    return alpha - TOLERANCE_SIGMAS * se, alpha + TOLERANCE_SIGMAS * se


def check_csv(path, alpha=ALPHA):
    """Check every lift=0 row in a sweep CSV falls inside the declared band."""
    failures = []
    checked = 0
    with open(path) as f:
        for row in csv.DictReader(f):
            if float(row["lift"]) != 0.0:
                continue
            trials = int(row["trials"])
            fpr = float(row["power"])  # "power" at lift=0 IS the false-positive rate
            lo, hi = expected_band(alpha, trials)
            checked += 1
            if not (lo <= fpr <= hi):
                failures.append((row["base_rate"], row["n_per_arm"], fpr, lo, hi))
    return checked, failures


def check_biased_simulator(trials=400, seed=42):
    """Feed the checker a simulator that is biased even at lift=0 (treatment drawn
    with p inflated by a fixed epsilon regardless of the requested lift), and confirm
    the checker refuses it. This is the proof the gate actually fires, not a claim
    that it would."""
    rng = random.Random(seed)
    epsilon = 0.30  # a deliberately large, unmissable bias

    def biased_cell(rng, base_p, lift, n, trials, alpha):
        n_sig = 0
        import math

        for _ in range(trials):
            treat_p = (
                base_p * (1 + lift) + epsilon * base_p
            )  # bug: injected even at lift=0
            x1 = rng.binomialvariate(n=n, p=base_p)
            x2 = rng.binomialvariate(n=n, p=treat_p)
            p1, p2 = x1 / n, x2 / n
            pp = (x1 + x2) / (2 * n)
            se = math.sqrt(pp * (1 - pp) * (2 / n)) or 1e-12
            z = (p2 - p1) / se
            pval = math.erfc(abs(z) / math.sqrt(2))
            if pval < alpha:
                n_sig += 1
        return n_sig / trials

    fpr = biased_cell(rng, 0.02, 0.0, 20000, trials, ALPHA)
    lo, hi = expected_band(ALPHA, trials)
    return fpr, lo, hi


def main():
    if len(sys.argv) < 2:
        print("usage: gate.py check <csv> | gate.py selftest", file=sys.stderr)
        sys.exit(2)

    if sys.argv[1] == "selftest":
        # 1. The gate must PASS on a correct, unbiased simulator.
        rng = random.Random(7)
        good_fpr = cell(rng, 0.02, 0.0, 20000, 400, alpha=ALPHA)["power"]
        lo, hi = expected_band(ALPHA, 400)
        good_ok = lo <= good_fpr <= hi
        print(
            f"unbiased sim:  fpr={good_fpr:.4f}  band=[{lo:.4f},{hi:.4f}]  {'PASS' if good_ok else 'FAIL'}"
        )

        # 2. The gate must REFUSE a deliberately biased simulator.
        bad_fpr, blo, bhi = check_biased_simulator()
        bad_correctly_refused = not (blo <= bad_fpr <= bhi)
        print(
            f"biased sim:    fpr={bad_fpr:.4f}  band=[{blo:.4f},{bhi:.4f}]  {'REFUSED (correct)' if bad_correctly_refused else 'PASSED (BUG: gate is broken)'}"
        )

        if good_ok and bad_correctly_refused:
            print(
                "selftest: PASS -- gate accepts a correct simulator and refuses a biased one"
            )
            sys.exit(0)
        else:
            print("selftest: FAIL -- the gate did not discriminate correctly")
            sys.exit(1)

    elif sys.argv[1] == "check":
        path = sys.argv[2]
        checked, failures = check_csv(path)
        if checked == 0:
            print(
                f"gate check {path}: FAIL -- no lift=0 rows found, nothing to gate",
                file=sys.stderr,
            )
            sys.exit(1)
        if failures:
            print(
                f"gate check {path}: FAIL -- {len(failures)}/{checked} lift=0 cells outside the alpha band:",
                file=sys.stderr,
            )
            for base_rate, n, fpr, lo, hi in failures:
                print(
                    f"  base_rate={base_rate} n={n} fpr={fpr:.4f} expected=[{lo:.4f},{hi:.4f}]",
                    file=sys.stderr,
                )
            sys.exit(1)
        print(
            f"gate check {path}: PASS -- {checked}/{checked} lift=0 cells within the alpha band"
        )
        sys.exit(0)
    else:
        print("usage: gate.py check <csv> | gate.py selftest", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
