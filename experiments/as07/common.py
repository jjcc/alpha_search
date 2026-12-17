"""AS07 shared config, hashing and atomic output helpers."""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import platform
import subprocess
from pathlib import Path
from typing import Any, Mapping

import polars as pl


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


def load_config(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_absolute():
        p = REPO_ROOT / p
    cfg = json.loads(p.read_text())
    cfg["_config_path"] = str(p.resolve())
    cfg["_repo_root"] = str(REPO_ROOT)
    for key in ("base_config",):
        q = Path(cfg.get(key, ""))
        if not q.is_absolute():
            q = REPO_ROOT / q
        cfg["_base_config_path"] = str(q.resolve())
        cfg["_base_config"] = json.loads(q.read_text())
    return cfg


def public_config(config: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in config.items() if not k.startswith("_")}


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def object_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def file_hash(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_path(config: Mapping[str, Any], key_or_path: str) -> Path:
    if key_or_path in config.get("paths", {}):
        val = config["paths"][key_or_path]
    elif key_or_path in config and isinstance(config[key_or_path], str) and key_or_path != "base_config":
        val = config[key_or_path]
    elif key_or_path in config.get("_base_config", {}).get("paths", {}):
        val = config["_base_config"]["paths"][key_or_path]
    else:
        val = key_or_path
    p = Path(val)
    if not p.is_absolute():
        p = p if p.is_absolute() else Path(config.get("_repo_root", REPO_ROOT)) / p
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


def implementation_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(PACKAGE_DIR.glob("*.py")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def git_state() -> dict[str, Any]:
    out: dict[str, Any] = {"head": None, "branch": None, "status": None, "dirty": None}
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
