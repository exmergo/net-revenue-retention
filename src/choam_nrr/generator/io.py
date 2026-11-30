"""Deterministic writers: fixed row order, '\\n' line endings, sorted JSON keys, UTF-8."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def write_csv(path: Path, header: list[str], rows: list[list], delimiter: str = ",") -> int:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    write_text(path, buf.getvalue())
    return len(rows)


def write_jsonl(path: Path, records: list[dict]) -> int:
    lines = [
        json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")) for r in records
    ]
    write_text(path, "\n".join(lines) + ("\n" if lines else ""))
    return len(records)
