"""Design-partner agreements sheet (Google Sheets export)."""

from __future__ import annotations

from pathlib import Path

from .io import write_csv
from .model import World
from .simulate import rng_for


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    rng = rng_for(seed, "render-dp")
    header = ["Company", "Start date", "Free period", "Converted?", "Champion", "Notes"]
    rows = []
    for r in sorted(world.design_partner_rows, key=lambda r: r["Company"].lower()):
        rows.append([r[h] for h in header])
        if rng.random() < 0.15:
            rows.append([""] * len(header))
    rows.insert(len(rows) // 2, ["", "", "", "", "", "TODO: move Q1 cohort to new tab"])
    rows.append([""] * len(header))
    rows.append(["", "", "", "", "", "Last updated by RevOps; free period starts at kickoff"])
    n = write_csv(root / "raw" / "design_partners" / "agreements.csv", header, rows)
    return {"design_partner_agreements": n}
