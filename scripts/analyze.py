"""Aggregate replication CSVs into results/summary.md and print the headline to stdout.

Also checks replication spread: any (base_rate, lift, n) cell where power varies by
more than 20% relative across replications is flagged, not hidden.
"""

import csv
import glob
import sys
from collections import defaultdict

REP_SPREAD_THRESHOLD = 0.20


def load_reps(pattern="results/raw/rep*.csv"):
    files = sorted(f for f in glob.glob(pattern) if "peeking" not in f)
    data = defaultdict(list)  # (base_rate, lift, n) -> [power, power, power]
    exagg = defaultdict(list)  # (base_rate, lift, n) -> [ratio, ...] (lift != 0 only)
    for path in files:
        with open(path) as f:
            for row in csv.DictReader(f):
                key = (
                    float(row["base_rate"]),
                    float(row["lift"]),
                    int(row["n_per_arm"]),
                )
                data[key].append(float(row["power"]))
                if row["exaggeration_ratio"]:
                    exagg[key].append(float(row["exaggeration_ratio"]))
    return files, data, exagg


def load_peeking(pattern="results/raw/rep*-peeking.csv"):
    files = sorted(glob.glob(pattern))
    vals = []
    for path in files:
        with open(path) as f:
            row = next(csv.DictReader(f))
            vals.append(float(row["fpr_peeking"]))
    return vals


def min_sessions_for_power(data, base_rate, lift, target=0.80):
    """Smallest n_per_arm (across the sweep's n grid) whose mean power across reps
    reaches target, or None if the sweep's ceiling never reaches it."""
    rows = sorted(
        (n, sum(p) / len(p))
        for (b, lf, n), p in data.items()
        if b == base_rate and lf == lift
    )
    for n, power in rows:
        if power >= target:
            return n, power
    return None, rows[-1][1] if rows else None


def spread_flags(data):
    flags = []
    for key, powers in data.items():
        if len(powers) < 2:
            continue
        lo, hi = min(powers), max(powers)
        if hi > 0 and (hi - lo) / max(hi, 1e-9) > REP_SPREAD_THRESHOLD:
            flags.append((key, lo, hi))
    return flags


def main():
    files, data, exagg = load_reps()
    peeking = load_peeking()
    n_reps = len(files)

    BASE_RATES = [0.005, 0.02, 0.08]
    LIFTS = [0.011, 0.033, 0.10]

    lines = []
    lines.append("# search-relevance-ab-power -- summary")
    lines.append("")
    lines.append(
        f"Replications: {n_reps}. Alpha: 0.05 (two-sided two-proportion z-test)."
    )
    lines.append("")

    lines.append("## Minimum sessions per arm for 80% power")
    lines.append("")
    lines.append(
        "| base rate | relative lift | min sessions/arm (80% power) | power at that n |"
    )
    lines.append("|---|---|---|---|")
    headline = None
    for base_rate in BASE_RATES:
        for lift in LIFTS:
            n, power = min_sessions_for_power(data, base_rate, lift)
            n_str = f"{n:,}" if n else f"not reached (ceiling {power:.0%})"
            lines.append(f"| {base_rate:.1%} | {lift:.1%} | {n_str} | {power:.0%} |")
            if base_rate == 0.02 and abs(lift - 0.011) < 1e-9:
                headline = (n, power)
    lines.append("")

    lines.append(
        "## Exaggeration ratio (mean observed lift among significant results / true lift)"
    )
    lines.append("")
    lines.append("| base rate | relative lift | n/arm | exaggeration ratio |")
    lines.append("|---|---|---|---|")
    for base_rate in BASE_RATES:
        for lift in LIFTS:
            rows = sorted(
                (n, r)
                for (b, lf, n), rs in exagg.items()
                if b == base_rate and lf == lift
                for r in [sum(rs) / len(rs)]
                if rs
            )
            for n, ratio in rows[:6]:  # smaller n's are the interesting/noisy end
                lines.append(f"| {base_rate:.1%} | {lift:.1%} | {n:,} | {ratio:.2f}x |")
    lines.append("")

    lines.append("## Control gate: false-positive rate at lift=0")
    lines.append("")
    lines.append(
        "Every lift=0 cell across every replication must land within a declared "
        "4-sigma band around alpha=0.05. Checked by `scripts/gate.py check` per replication."
    )
    lines.append("")

    lines.append(
        "## Peeking vs fixed horizon (base_rate=2%, n=100,000/arm, 14 daily checks)"
    )
    lines.append("")
    if peeking:
        mean_peek = sum(peeking) / len(peeking)
        lines.append(
            f"Mean false-positive rate under daily-peek-and-stop across {len(peeking)} reps: **{mean_peek:.1%}** "
            f"vs the declared alpha of 5.0% under a single fixed-horizon test at the same n."
        )
        lines.append("")
        lines.append(f"Per-rep: {', '.join(f'{v:.1%}' for v in peeking)}")
    lines.append("")

    flags = spread_flags(data)
    lines.append("## Replication spread")
    lines.append("")
    if flags:
        lines.append(
            f"**{len(flags)} cells disagree by more than {REP_SPREAD_THRESHOLD:.0%} relative across replications:**"
        )
        lines.append("")
        for (b, lf, n), lo, hi in flags[:30]:
            lines.append(
                f"- base={b:.1%} lift={lf:.1%} n={n:,}: power range [{lo:.2f}, {hi:.2f}]"
            )
    else:
        lines.append(
            f"No cell disagrees by more than {REP_SPREAD_THRESHOLD:.0%} relative across the {n_reps} replications."
        )
    lines.append("")

    with open("results/summary.md", "w") as f:
        f.write("\n".join(lines) + "\n")

    # stdout: plain summary
    print("=" * 60)
    print("search-relevance-ab-power -- plain summary")
    print("=" * 60)
    if headline and headline[0]:
        print(
            f"Minimum sessions/arm for 80% power at base=2%, lift=1.1%: {headline[0]:,} (power {headline[1]:.0%})"
        )
    else:
        print(
            f"At base=2%, lift=1.1%: 80% power NOT reached within the swept range (ceiling {headline[1]:.0%} at 10,000,000/arm)"
            if headline
            else "no data"
        )
    if peeking:
        print(
            f"Peeking false-positive rate: {sum(peeking) / len(peeking):.1%} (fixed-horizon alpha: 5.0%)"
        )
    print(f"Replication spread flags: {len(flags)}")
    print("Full table: results/summary.md")

    sys.exit(0)


if __name__ == "__main__":
    main()
