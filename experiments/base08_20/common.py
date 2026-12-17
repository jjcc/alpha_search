"""Common config, hashing, atomic I/O and report helpers for AS08-AS20."""
from __future__ import annotations

from datetime import UTC, datetime, date
import hashlib
import json
import math
import platform
import subprocess
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
BATCH_DIR = REPO_ROOT / "experiments" / "base08_20"


def load_config(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_absolute():
        p = REPO_ROOT / p
    cfg = json.loads(p.read_text())
    cfg["_config_path"] = str(p.resolve())
    cfg["_repo_root"] = str(REPO_ROOT)
    for key in ("as05r_config", "as06_config"):
        val = cfg.get(key) or cfg.get("paths", {}).get(key)
        if not val:
            continue
        q = Path(val)
        if not q.is_absolute():
            q = REPO_ROOT / q
        if q.exists() and q.is_file():
            cfg[f"_{key}_resolved"] = str(q.resolve())
            cfg[f"_{key}_obj"] = json.loads(q.read_text())
    return cfg


def public_config(c: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in c.items() if not str(k).startswith("_")}


def canonical_json(v: Any) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def object_hash(v: Any) -> str:
    return hashlib.sha256(canonical_json(v).encode()).hexdigest()


def file_hash(p: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for ch in iter(lambda: f.read(chunk_size), b""):
            h.update(ch)
    return h.hexdigest()


def resolve_path(config: Mapping[str, Any], key_or_path: str | Path) -> Path:
    if isinstance(key_or_path, str) and key_or_path in config.get("paths", {}):
        val = config["paths"][key_or_path]
    elif isinstance(key_or_path, str) and key_or_path in config and isinstance(config[key_or_path], str):
        val = config[key_or_path]
    else:
        val = key_or_path
    p = Path(str(val))
    if not p.is_absolute():
        p = Path(config.get("_repo_root", REPO_ROOT)) / p
    return p.resolve()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True, default=str) + "\n")
    tmp.replace(path)


def write_csv(path: Path, df: pl.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    df.write_csv(tmp)
    tmp.replace(path)


def implementation_hash(namespace_dir: Path | None = None) -> str:
    root = namespace_dir or BATCH_DIR
    h = hashlib.sha256()
    for p in sorted(root.glob("*.py")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    for sub in sorted((REPO_ROOT / "experiments").glob("as[0-2][0-9]")):
        if sub.name not in {f"as{n:02d}" for n in range(8, 21)}:
            continue
        for p in sorted(sub.glob("*.py")):
            h.update(str(p.relative_to(REPO_ROOT)).encode() + b"\0" + p.read_bytes() + b"\0")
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


def jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, np.ndarray):
        return [jsonable(x) for x in v.tolist()]
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (date, datetime)):
        return str(v)
    return v


def as_float(v: Any, default: float = 0.0) -> float:
    if v is None:
        return default
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def pct(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None or not math.isfinite(float(v)) else f"{100.0 * float(v):.{digits}f}%"


def money(v: float | None) -> str:
    return "n/a" if v is None or not math.isfinite(float(v)) else f"${float(v):,.2f}"


def num(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None or not math.isfinite(float(v)) else f"{float(v):.{digits}f}"


PRIORS = {
    "AS08": ("Sector-relative momentum", "High", "Very high"),
    "AS09": ("Residual momentum", "High", "Very high"),
    "AS10": ("52-week high proximity", "High", "High"),
    "AS11": ("Short-term mean reversion within long-term uptrends", "High", "Very high"),
    "AS12": ("Multi-horizon trend agreement", "High", "Very high"),
    "AS13": ("Volatility contraction and expansion", "Medium-high", "Very high"),
    "AS14": ("Relative strength emergence", "High", "Very high"),
    "AS15": ("Momentum acceleration and deceleration", "Medium-high", "Very high"),
    "AS16": ("Gap continuation and reversal", "Medium-high", "Very high"),
    "AS17": ("Sector leadership transition", "Medium-high", "High"),
    "AS18": ("Market breadth and participation", "Medium", "High"),
    "AS19": ("Trend-based exposure management", "High", "Very high"),
    "AS20": ("Earnings and fundamental momentum", "High", "Very high"),
}
