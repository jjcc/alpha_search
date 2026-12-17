"""Common helpers for AS11R."""
from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import subprocess
from typing import Any, Mapping

import numpy as np
import polars as pl

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


def resolve_path(value: str | Path) -> Path:
    p = Path(str(value))
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p.resolve()


def load_config(path: str | Path) -> dict[str, Any]:
    p = resolve_path(path)
    cfg = json.loads(p.read_text())
    cfg["_config_path"] = str(p)
    cfg["_repo_root"] = str(REPO_ROOT)
    return cfg


def canonical_json(v: Any) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def object_hash(v: Any) -> str:
    return hashlib.sha256(canonical_json(v).encode()).hexdigest()


def file_hash(p: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, np.ndarray):
        return [jsonable(x) for x in v.tolist()]
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (date, datetime)):
        return str(v)
    return v


def write_json(path: str | Path, value: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(jsonable(value), indent=2, sort_keys=True) + "\n")
    tmp.replace(p)


def write_csv(path: str | Path, rows: list[dict[str, Any]] | pl.DataFrame) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    if isinstance(rows, pl.DataFrame):
        rows.write_csv(tmp)
    elif not rows:
        pl.DataFrame().write_csv(tmp)
    else:
        pl.DataFrame(rows, infer_schema_length=None, strict=False).write_csv(tmp)
    tmp.replace(p)


def implementation_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(PACKAGE_DIR.glob("*.py")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def git_state() -> dict[str, Any]:
    out = {}
    for key, cmd in (("head", ["git", "rev-parse", "HEAD"]), ("branch", ["git", "rev-parse", "--abbrev-ref", "HEAD"]),
                     ("status", ["git", "status", "--porcelain=v1"])):
        try:
            res = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=True)
            out[key] = res.stdout.strip()
        except Exception as exc:
            out[key] = f"error: {exc}"
    out["dirty"] = bool(str(out.get("status", "")).strip())
    return out


def pct(v: float | None, digits: int = 2) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"{100.0 * float(v):.{digits}f}%"


def money(v: float | None) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"${float(v):,.2f}"


def num(v: float | None, digits: int = 2) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"{float(v):.{digits}f}"


class Logger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.start = __import__("time").monotonic()

    def log(self, msg: str) -> None:
        import time
        line = f"[{time.monotonic() - self.start:8.2f}s] {msg}"
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)
