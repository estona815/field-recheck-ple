"""Bounded insertion search with explicit planning reserves, no evaluator input."""
from copy import copy
from random import Random
from lift_plan import block, portfolio, schedule

def priorities(job, order):
    seen = {None}
    for lift in order:
        if job.earlier[lift] not in seen or not job.pre[lift] <= seen:
            return False
        seen.add(lift)
    return True

def key(pair):
    metrics, _ = pair
    return (metrics["sum_finishes"], metrics["last_reshore"],
            metrics["last_activity"], metrics["peak"]["crane_shift_hours"])

def alternatives(job, steps=2400):
    """A study margin on stock avoids plans that depend on every last square foot."""
    study = copy(job)
    study.p = job.p.copy()
    study.p["shoring_stock_sf"] *= 0.99
    study.p["crane_shift_hours"] -= 0.50
    blocks = {i: block(study, i) for i in job.work}
    seeds = portfolio(study)
    rng = Random(7)
    pool = {}
    for seed in seeds:
        order = list(seed[1])
        if not priorities(job, order):
            raise ValueError("Unordered starting priorities")
        best = seed
        pool[tuple(sorted(best[1].items()))] = best
        for _ in range(steps if len(order) > 1 else 0):
            a, b = rng.sample(range(len(order)), 2)
            trial = order.copy()
            trial.insert(a, trial.pop(b))
            if not priorities(job, trial):
                continue
            result = schedule(study, blocks, trial)
            if result and key(result) <= key(best):
                order, best = trial, result
                pool[tuple(sorted(best[1].items()))] = best
    # All alternatives have the same physical design. Use the sum of zone
    # finish days as the variable part of the programme price.
    pool = list(pool.values())
    cheap = min(pool, key=key)
    near = [r for r in pool if key(r)[0]*100 <= key(cheap)[0]*101]
    early = min(near, key=lambda r: (key(r)[1], key(r)[2], key(r)[0], key(r)[3]))
    spare = min(near, key=lambda r: (key(r)[3], key(r)))
    result = []
    for candidate in [cheap, early, spare]:
        if candidate not in result:
            result.append(candidate)
    return result
