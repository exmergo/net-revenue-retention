"""Daily FX rates with weekend and holiday gaps."""

from __future__ import annotations

from pathlib import Path

from .io import write_csv
from .model import World


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    rows = []
    for cur, series in world.fx.items():
        pair = f"{cur.upper()}USD"
        for d, rate in series.items():
            rows.append([d, pair, rate])
    rows.sort()
    return {
        "fx_rates": write_csv(
            root / "raw" / "fx" / "rates.csv", ["date", "currency_pair", "rate"], rows
        )
    }
