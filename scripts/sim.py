"""Core simulation: two-proportion z-test power/FPR/exaggeration for a search-ranking A/B test.

Pinned: Python 3.13 (any 3.12+ works -- needs random.binomialvariate).
No third-party deps. Stdlib only: random, math, statistics.

Test used: two-sided two-proportion z-test (pooled variance), alpha declared by caller.
Rationale for two-sided: a ranking change can regress CVR as easily as it lifts it, and a
one-sided test would blind the rig to that half of outcomes.
"""

import math

ALPHA = 0.05  # declared input, not derived from any run -- see gate.py


def z_test_two_sided(x1, n1, x2, n2):
    """Pooled two-proportion z-test. Returns (z, p_two_sided). x2/n2 is treatment."""
    p1, p2 = x1 / n1, x2 / n2
    p_pool = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (p2 - p1) / se
    # two-sided p-value from standard normal via erf
    p = math.erfc(abs(z) / math.sqrt(2))
    return z, p


def run_trial(rng, base_p, lift, n_per_arm):
    """One simulated A/B trial. Returns (observed_relative_lift, p_value)."""
    treat_p = base_p * (1 + lift)
    x_ctrl = rng.binomialvariate(n=n_per_arm, p=base_p)
    x_treat = rng.binomialvariate(n=n_per_arm, p=treat_p)
    _, p = z_test_two_sided(x_ctrl, n_per_arm, x_treat, n_per_arm)
    ctrl_rate = x_ctrl / n_per_arm
    treat_rate = x_treat / n_per_arm
    observed_lift = (treat_rate - ctrl_rate) / ctrl_rate if ctrl_rate > 0 else 0.0
    return observed_lift, p


def cell(rng, base_p, lift, n_per_arm, trials, alpha=ALPHA):
    """Run `trials` independent A/B trials for one (base_p, lift, n) cell.

    Returns dict: power (frac significant), n_sig, observed lifts among significant
    trials, mean_observed_lift_given_sig, exaggeration_ratio.
    """
    n_sig = 0
    sig_lifts = []
    for _ in range(trials):
        obs_lift, p = run_trial(rng, base_p, lift, n_per_arm)
        if p < alpha:
            n_sig += 1
            sig_lifts.append(obs_lift)
    power = n_sig / trials
    if sig_lifts and lift != 0:
        mean_sig_lift = sum(sig_lifts) / len(sig_lifts)
        exaggeration = mean_sig_lift / lift
    elif sig_lifts:
        mean_sig_lift = sum(sig_lifts) / len(sig_lifts)
        exaggeration = (
            None  # undefined at lift=0 -- these are false positives, not "wins"
        )
    else:
        mean_sig_lift = None
        exaggeration = None
    return {
        "power": power,
        "n_sig": n_sig,
        "trials": trials,
        "mean_sig_lift": mean_sig_lift,
        "exaggeration_ratio": exaggeration,
    }


def peeking_trial(rng, base_p, lift, n_per_arm, checkpoints, alpha=ALPHA):
    """One trial checked at each of `checkpoints` fractions of n_per_arm, stopping at
    first significance ("peek and stop"). Returns True if ever significant."""
    treat_p = base_p * (1 + lift)
    prev_frac = 0.0
    x_ctrl = x_treat = 0
    n_ctrl_so_far = n_treat_so_far = 0
    for frac in checkpoints:
        chunk_n = round(n_per_arm * (frac - prev_frac))
        prev_frac = frac
        if chunk_n <= 0:
            continue
        x_ctrl += rng.binomialvariate(n=chunk_n, p=base_p)
        x_treat += rng.binomialvariate(n=chunk_n, p=treat_p)
        n_ctrl_so_far += chunk_n
        n_treat_so_far += chunk_n
        if n_ctrl_so_far < 2 or n_treat_so_far < 2:
            continue
        _, p = z_test_two_sided(x_ctrl, n_ctrl_so_far, x_treat, n_treat_so_far)
        if p < alpha:
            return True
    return False


def peeking_fpr(rng, base_p, n_per_arm, trials, n_checks=10, alpha=ALPHA):
    """False-positive rate under daily-peek-and-stop at lift=0 (the control condition)."""
    checkpoints = [(i + 1) / n_checks for i in range(n_checks)]
    hits = sum(
        peeking_trial(rng, base_p, 0.0, n_per_arm, checkpoints, alpha)
        for _ in range(trials)
    )
    return hits / trials
