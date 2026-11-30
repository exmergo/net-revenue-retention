"""Usage metering: sparse daily credits per workspace."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import clock
from .io import write_csv
from .model import World
from .simulate import rng_for


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    """Sparse daily metering per workspace, filed by ingestion month (late rows land later)."""
    export_last = clock.last_day(clock.N_MONTHS - 1)
    by_file = defaultdict(list)
    for u in world.usage:
        rng = rng_for(seed, f"usage:{u.workspace}:{u.month}")
        days = u.active_days
        for kind, total in (("billable", u.billable), ("promo", u.promo)):
            if total <= 0:
                continue
            use_days = (
                days if kind == "billable" else sorted(rng.sample(days, max(1, len(days) // 4)))
            )
            weights = [rng.uniform(0.5, 1.5) for _ in use_days]
            wsum = sum(weights)
            parts = [int(total * w / wsum) for w in weights]
            parts[-1] += total - sum(parts)
            y, m = clock.ym(u.month)
            for d, credits in zip(use_days, parts, strict=True):
                if credits <= 0:
                    continue
                event = datetime(y, m, d, tzinfo=UTC)
                lag = 0 if rng.random() < 0.9 else rng.randint(1, 5)
                if (event + timedelta(days=lag)).date() > export_last:
                    lag = 0
                ingested = event + timedelta(
                    days=lag,
                    hours=rng.randint(1, 23),
                    minutes=rng.randint(0, 59),
                    seconds=rng.randint(0, 59),
                )
                by_file[ingested.strftime("%Y-%m")].append(
                    [
                        event.date().isoformat(),
                        u.workspace,
                        credits,
                        kind,
                        ingested.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    ]
                )
    n = 0
    for month, rows in sorted(by_file.items()):
        rows.sort(key=lambda r: (r[4], r[1], r[3], r[0]))
        n += write_csv(
            root / "raw" / "usage" / f"{month}.csv",
            ["event_date", "workspace_id", "credits", "credit_type", "ingested_at"],
            rows,
        )
    return {"usage_daily": n}
