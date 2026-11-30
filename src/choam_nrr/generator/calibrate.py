"""Solve the calibration knobs so the planted findings of #1 hold, then print them for config.py.

    uv run --frozen python -m choam_nrr.generator.calibrate

Each knob drives one target and leaves the others' bases untouched (all growth is anchored at
Oct 2025, the base month of the Oct 2026 headline):

* ``n_churn``        -> GRR ~88%          (how many base parents churn in the headline year)
* ``seat_growth``    -> naive NRR ~94%    (subscription seat expansion)
* ``manual_growth``  -> committed ~104%   (sales-led manual contract expansion)
* ``usage_growth``   -> NRR per motion    (agent-credit growth; the overall ~117% follows from
                                           the motion mix, shifting all motions equally if needed)
"""

from __future__ import annotations

from dataclasses import replace

from . import clock
from .metrics import Ledger, summarize
from .simulate import Builder, Knobs, make_plan

TARGETS = {
    "governed": 1.17,
    "naive": 0.94,
    "committed": 1.04,
    "grr": 0.88,
    "design_partner": 1.40,
    "free_trial": 0.95,
    "direct": 1.15,
    "reseller": 1.05,
}
MOTIONS = ("design_partner", "free_trial", "direct", "reseller")
M = clock.HEADLINE


def evaluate(plan, knobs: Knobs) -> dict:
    world = Builder(plan, knobs).build()
    led = Ledger(world)
    gov = led.retention("governed", M)
    out = {"world": world}
    s = summarize(gov)
    out["governed"], out["committed"], out["grr"] = s["nrr"], s["nrr_committed"], s["grr"]
    out["naive"] = summarize(led.retention("naive", M))["nrr"]
    base_total = float(s["base_arr"])
    for motion in MOTIONS:
        keys = {k for k, p in world.parents.items() if p.motion == motion}
        rows = [r for r in gov if r[0] in keys]
        ms = summarize(rows)
        out[motion] = ms["nrr"]
        out[f"w_{motion}"] = float(ms["base_arr"]) / base_total
    return out


def bisect(plan, knobs, setter, key, target, lo, hi, iters=22):
    for _ in range(iters):
        mid = (lo + hi) / 2
        value = evaluate(plan, setter(knobs, mid))[key]
        if value < target:
            lo = mid
        else:
            hi = mid
    return setter(knobs, round((lo + hi) / 2, 6))


def solve(seed=None) -> Knobs:
    plan = make_plan(seed) if seed is not None else make_plan()
    knobs = Knobs(
        seat_growth=1.5, manual_growth=0.5, usage_growth={m: 1.5 for m in MOTIONS}, n_churn=30
    )
    for _ in range(3):
        best = min(
            range(90),
            key=lambda n: abs(evaluate(plan, replace(knobs, n_churn=n))["grr"] - TARGETS["grr"]),
        )
        knobs = replace(knobs, n_churn=best)
        knobs = bisect(
            plan, knobs, lambda k, v: replace(k, seat_growth=v), "naive", TARGETS["naive"], 0.0, 8.0
        )
        knobs = bisect(
            plan,
            knobs,
            lambda k, v: replace(k, manual_growth=v),
            "committed",
            TARGETS["committed"],
            0.0,
            8.0,
        )
        ev = evaluate(plan, knobs)
        delta = TARGETS["governed"] - sum(ev[f"w_{m}"] * TARGETS[m] for m in MOTIONS)
        for motion in MOTIONS:

            def setter(k, v, motion=motion):
                return replace(k, usage_growth={**k.usage_growth, motion: v})

            knobs = bisect(plan, knobs, setter, motion, TARGETS[motion] + delta, 0.3, 8.0)
    return knobs


def report(knobs: Knobs, seed=None) -> dict:
    plan = make_plan(seed) if seed is not None else make_plan()
    ev = evaluate(plan, knobs)
    return {k: v for k, v in ev.items() if k != "world"}


if __name__ == "__main__":
    k = solve()
    print(f"SEAT_GROWTH_SCALE = {k.seat_growth}")
    print(f"MANUAL_GROWTH_SCALE = {k.manual_growth}")
    print("USAGE_GROWTH = {" + ", ".join(f'"{m}": {v}' for m, v in k.usage_growth.items()) + "}")
    print(f"N_CHURN = {k.n_churn}")
    for key, value in report(k).items():
        print(f"# {key}: {value:.4f}")
