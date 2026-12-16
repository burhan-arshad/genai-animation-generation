"""Small statistics for small data (no numpy, no scipy, no I/O). The channel has tens of videos, not thousands, so every number here is built to be
honest about that: shrinkage instead of raw averages for tiny samples, rank-based scores that an outlier cannot dominate, bootstrap and permutation
tests with a fixed seed (the same data always gives the same answer), and a false-discovery correction because the learner looks at many things at once."""
from __future__ import annotations

import math
import random
from statistics import mean, median

LEVELS = ("LOW", "MEDIUM", "HIGH")
SEED = 20260101


def rank_percentiles(values: list) -> list:
    """Each value -> its place among the others, 0..1 (ties share the middle). None stays None. One value alone is 0.5: it says nothing."""
    xs = sorted(v for v in values if v is not None)
    if len(xs) < 2:
        return [0.5 if v is not None else None for v in values]
    return [None if v is None else (sum(1 for x in xs if x < v) + 0.5 * sum(1 for x in xs if x == v)) / len(xs) for v in values]


def percentile_in(pool: list, v) -> float | None:
    """Where v would stand among the values of `pool` (0..1); None when there is nothing to compare with."""
    xs = [x for x in pool if x is not None]
    if v is None or len(xs) < 2:
        return None
    return (sum(1 for x in xs if x < v) + 0.5 * sum(1 for x in xs if x == v)) / len(xs)


def shrink(obs: float, n: float, prior: float, k: float) -> float:
    """Empirical-Bayes shrinkage: an average measured on n samples is pulled towards the prior with the weight of k samples.
    4 viewers who watched 100% say almost nothing (stays near the prior); 400 viewers who watched 40% say a lot (stays near 40%)."""
    n = max(0.0, float(n))
    return (n * obs + k * prior) / (n + k) if (n + k) > 0 else prior


def _perm_p(a: list[float], b: list[float], B: int, rnd: random.Random) -> float:
    """two-sided permutation test for a difference in means (a add-one correction: a p-value is never 0)"""
    obs = abs(mean(a) - mean(b))
    pool, na, hit = a + b, len(a), 0
    for _ in range(B):
        rnd.shuffle(pool)
        if abs(mean(pool[:na]) - mean(pool[na:])) >= obs - 1e-12:
            hit += 1
    return (hit + 1) / (B + 1)


def compare(a: list[float], b: list[float], B: int = 2000, seed: int = SEED) -> dict:
    """group a against group b: effect (mean a - mean b), permutation p-value, bootstrap intervals (80% and 90%) of the effect"""
    if len(a) < 2 or len(b) < 2:
        return {"effect": (mean(a) - mean(b)) if a and b else 0.0, "p": 1.0, "ci80": (-1.0, 1.0), "ci90": (-1.0, 1.0)}
    rnd = random.Random(seed + len(a) * 31 + len(b))
    p = _perm_p(list(a), list(b), B, rnd)
    diffs = sorted(mean(rnd.choices(a, k=len(a))) - mean(rnd.choices(b, k=len(b))) for _ in range(B))
    q = lambda f: diffs[min(B - 1, max(0, int(f * B)))]
    return {"effect": mean(a) - mean(b), "p": p, "ci80": (q(0.10), q(0.90)), "ci90": (q(0.05), q(0.95))}


def cluster_mean_ci(items: list[tuple], B: int = 2000, seed: int = SEED) -> dict:
    """items = (cluster, value). The mean value with a bootstrap interval that resamples whole clusters (the videos): the shots of one video are not
    independent of each other, so counting every shot as a separate sample would claim far more certainty than the data has."""
    by: dict = {}
    for c, v in items:
        by.setdefault(c, []).append(v)
    cl = list(by.values())
    allv = [v for _, v in items]
    if not allv:
        return {"mean": 0.0, "ci80": (0.0, 0.0), "ci90": (0.0, 0.0), "clusters": 0, "n": 0}
    if len(cl) < 2:
        return {"mean": mean(allv), "ci80": (-1e9, 1e9), "ci90": (-1e9, 1e9), "clusters": len(cl), "n": len(allv)}
    rnd = random.Random(seed + len(allv))
    ms = []
    for _ in range(B):
        pick = rnd.choices(cl, k=len(cl))
        flat = [v for g in pick for v in g]
        ms.append(mean(flat))
    ms.sort()
    q = lambda f: ms[min(B - 1, max(0, int(f * B)))]
    return {"mean": mean(allv), "ci80": (q(0.10), q(0.90)), "ci90": (q(0.05), q(0.95)), "clusters": len(cl), "n": len(allv)}


def bh_qvalues(ps: list[float]) -> list[float]:
    """Benjamini-Hochberg: when twenty things are tested, one of them looks 'significant' by luck. q-values correct for that."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    q, prev = [1.0] * m, 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, ps[i] * m / rank)
        q[i] = min(1.0, prev)
    return q


def phi(x: list[bool], y: list[bool]) -> float:
    """how much two yes/no features move together (-1..1): a finding that moves with another feature cannot be credited to either alone"""
    n = len(x)
    if n < 4 or n != len(y):
        return 0.0
    a = sum(1 for i in range(n) if x[i] and y[i])
    b = sum(1 for i in range(n) if x[i] and not y[i])
    c = sum(1 for i in range(n) if not x[i] and y[i])
    d = n - a - b - c
    den = math.sqrt((a + b) * (c + d) * (a + c) * (b + d))
    return 0.0 if den == 0 else (a * d - b * c) / den


def confidence(n: int, n_rest: int, effect: float, p: float, q: float, ci80: tuple, ci90: tuple) -> str:
    """LOW: not enough evidence (the default). MEDIUM: repeated evidence, still needs a test. HIGH: consistent across a meaningful sample.
    Every rule needs the sample size, the size of the effect AND the statistics: a big effect on 3 videos stays LOW."""
    e = abs(effect)
    excl = lambda ci: ci[0] > 0 or ci[1] < 0
    if n >= 15 and n_rest >= 15 and e >= 0.10 and p <= 0.05 and q <= 0.10 and excl(ci90):
        return "HIGH"
    if n >= 8 and n_rest >= 8 and e >= 0.08 and p <= 0.10 and q <= 0.20 and excl(ci80):
        return "MEDIUM"
    return "LOW"


def spearman(x: list[float], y: list[float]) -> float:
    def rk(v):
        s = sorted(range(len(v)), key=lambda i: v[i])
        r, i = [0.0] * len(v), 0
        while i < len(s):
            j = i
            while j + 1 < len(s) and v[s[j + 1]] == v[s[i]]:
                j += 1
            for k in range(i, j + 1):
                r[s[k]] = (i + j) / 2
            i = j + 1
        return r
    if len(x) < 3 or len(x) != len(y):
        return 0.0
    a, b = rk(x), rk(y)
    ma, mb = mean(a), mean(b)
    den = math.sqrt(sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b))
    return 0.0 if den == 0 else sum((p - ma) * (q - mb) for p, q in zip(a, b)) / den


__all__ = ["LEVELS", "rank_percentiles", "percentile_in", "shrink", "compare", "cluster_mean_ci", "bh_qvalues", "phi", "confidence", "spearman", "mean", "median"]
