"""Small shared helpers for base verification 01."""
from __future__ import annotations

from datetime import UTC, date, datetime
import hashlib
import json
import math
import platform
from pathlib import Path
import subprocess
import time
from typing import Any, Mapping

import numpy as np
import polars as pl

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


def resolve_path(value: str | Path, root: Path | None = None) -> Path:
    p = Path(str(value))
    if not p.is_absolute():
        p = (root or REPO_ROOT) / p
    return p.resolve()


def load_config(path: str | Path) -> dict[str, Any]:
    p = resolve_path(path)
    cfg = json.loads(p.read_text())
    cfg["_config_path"] = str(p)
    cfg["_repo_root"] = str(REPO_ROOT)
    cfg["_config_dir"] = str(p.parent)
    return cfg


def canonical_json(v: Any) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def object_hash(v: Any) -> str:
    return hashlib.sha256(canonical_json(v).encode()).hexdigest()


def file_hash(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for ch in iter(lambda: f.read(chunk_size), b""):
            h.update(ch)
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
    if isinstance(v, (np.bool_,)):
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
    else:
        if not rows:
            pl.DataFrame().write_csv(tmp)
        else:
            pl.DataFrame(rows, infer_schema_length=None, strict=False).write_csv(tmp)
    tmp.replace(p)


def implementation_hash(package_dir: Path | None = None) -> str:
    root = package_dir or PACKAGE_DIR
    h = hashlib.sha256()
    for p in sorted(root.glob("*.py")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def git_state() -> dict[str, Any]:
    out: dict[str, Any] = {"head": None, "branch": None, "dirty": None, "status": None}
    try:
        out["head"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip()
        out["branch"] = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip()
        st = subprocess.run(["git", "status", "--porcelain=v1"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout
        out["status"] = st
        out["dirty"] = bool(st.strip())
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def dependency_versions() -> dict[str, str]:
    out = {"python": platform.python_version(), "platform": platform.platform()}
    for name in ("numpy", "polars", "pyarrow", "pytest"):
        try:
            mod = __import__(name)
            out[name] = str(getattr(mod, "__version__", "unknown"))
        except Exception:
            out[name] = "missing"
    return out


def money(v: float | None) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"${float(v):,.2f}"


def pct(v: float | None, digits: int = 2) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"{100.0 * float(v):.{digits}f}%"


def num(v: float | None, digits: int = 2) -> str:
    if v is None or not math.isfinite(float(v)):
        return "n/a"
    return f"{float(v):.{digits}f}"


class StageLogger:
    def __init__(self, log_path: str | Path):
        self.path = Path(log_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.start = time.monotonic()

    def log(self, message: str) -> None:
        elapsed = time.monotonic() - self.start
        line = f"[{elapsed:8.2f}s] {message}"
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)
