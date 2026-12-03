"""Predeclared paired-block analysis of nanosecond observations from Phase A.2."""

import random

import numpy as np


def rank(size, fraction):
    return int((size - 1) * fraction + 0.5)


def distribution(values):
    values = sorted(values)
    return {
        label: values[rank(len(values), fraction)] / 1e6
        for label, fraction in (
            ("min", 0),
            ("p50", 0.50),
            ("p90", 0.90),
            ("p95", 0.95),
            ("p99", 0.99),
            ("max", 1),
        )
    }


def paired_bounds(baseline, candidate):
    """Each matrix is indexed [chronological matched block, measured request]."""
    base, app = (np.asarray(x, dtype=np.int64) for x in (baseline, candidate))
    assert base.shape == app.shape == (20, 50) and min(base.min(), app.min()) > 0
    generator = random.Random(673)
    k = rank(1000, 0.95)
    ratios = []
    for _ in range(100):
        chosen = [[generator.randrange(20) for _ in range(20)] for _ in range(100)]
        p95 = []
        for samples in (base, app):
            pool = samples[chosen].reshape(100, 1000)
            p95.append(np.partition(pool, k, axis=1)[:, k])
        ratios.extend((p95[1] / p95[0]).tolist())
    return sorted(ratios)[rank(10000, 0.95)], ratios
