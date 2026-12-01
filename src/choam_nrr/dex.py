"""Run the pinned ``dex`` CLI and return its JSON envelope.

Every governed read in this package goes through here: ``dex transform build`` for builds,
``dex maintain`` for checks, ``dex explore semantic query`` for MetricFlow metrics and
``dex explore query`` (read-only, firewalled) for the documented ad-hoc reads.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


class DexError(RuntimeError):
    """Dex did not answer with an ``ok`` envelope."""

    def __init__(self, message: str, envelope: dict | None = None):
        super().__init__(message)
        self.envelope = envelope or {}


def executable() -> str:
    exe = Path(sys.executable).with_name("dex")
    return str(exe) if exe.exists() else (shutil.which("dex") or "dex")


def run(root: Path, *args: str, warehouse: Path | None = None, check: bool = True) -> dict:
    """``dex [--path warehouse] <args>`` in ``root``; the parsed envelope.

    ``warehouse`` also reaches dbt through ``$CHOAM_NRR_WAREHOUSE`` (profiles.yml reads it).
    With ``check``, anything but ``status: ok`` raises ``DexError``.
    """
    root = Path(root).resolve()
    argv = [executable()]
    if warehouse is not None:
        argv += ["--path", str(warehouse)]
    argv += list(args)
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    if warehouse is not None:
        env["CHOAM_NRR_WAREHOUSE"] = str(warehouse)
    proc = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True, check=False)
    try:
        envelope = json.loads(proc.stdout)
    except ValueError:
        raise DexError(
            f"dex {' '.join(args[:3])} returned no JSON envelope: {proc.stderr[-2000:]}"
        ) from None
    if check and envelope.get("status") != "ok":
        reason = envelope.get("reason") or "; ".join(map(str, envelope.get("errors") or []))
        raise DexError(f"dex {' '.join(args[:3])}: {reason or envelope.get('status')}", envelope)
    return envelope


def rows(envelope: dict) -> list[dict]:
    data = envelope["data"]
    if data.get("truncated"):
        raise DexError("dex truncated the result; narrow the query", envelope)
    return [dict(zip(data["columns"], row)) for row in data.get("cells", [])]
