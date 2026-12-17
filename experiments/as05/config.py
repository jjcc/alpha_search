"""Configuration, hashing and manifest helpers for the offline AS05 study."""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


def repo_root() -> Path:
    return REPO_ROOT


def load_config(path: str | Path) -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.is_absolute():
        config_path = REPO_ROOT / config_path
    config = json.loads(config_path.read_text())
    config["_config_path"] = str(config_path.resolve())
    config["_repo_root"] = str(REPO_ROOT)
    return config


def public_config(config: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in config.items() if not str(key).startswith("_")}


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def object_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def file_hash(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def implementation_files() -> list[Path]:
    files = sorted(PACKAGE_DIR.glob("*.py"))
    return files


def implementation_hash(files: list[Path] | None = None) -> str:
    digest = hashlib.sha256()
    for path in files or implementation_files():
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def resolve_path(config: Mapping[str, Any], key: str | Path) -> Path:
    """Resolve a path from the config or a relative source path against the repo root."""
    if isinstance(key, str) and key in config.get("paths", {}):
        value = config["paths"][key]
    else:
        value = key
    path = Path(str(value))
    if not path.is_absolute():
        path = Path(config.get("_repo_root", REPO_ROOT)) / path
    return path.resolve()


def git_state(root: Path | None = None) -> dict[str, Any]:
    repo = root or REPO_ROOT
    out: dict[str, Any] = {
        "head": None,
        "branch": None,
        "status": None,
        "dirty_diff_sha256": None,
        "dirty": None,
    }
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain=v1"], cwd=repo, capture_output=True, text=True, check=True).stdout
        diff = subprocess.run(["git", "diff", "--binary"], cwd=repo, capture_output=True, check=True).stdout
        out.update(head=head, branch=branch, status=status, dirty=bool(status.strip()), dirty_diff_sha256=hashlib.sha256(diff).hexdigest())
    except Exception as exc:  # pragma: no cover - git may be unavailable
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    for name in ("numpy", "polars", "pyarrow", "scipy", "pytest"):
        try:
            module = __import__(name)
            versions[name] = str(getattr(module, "__version__", "unknown"))
        except Exception:  # pragma: no cover
            versions[name] = "missing"
    return versions


def source_manifest(config: Mapping[str, Any]) -> dict[str, Any]:
    """Digest the exact source files used by the study."""
    files: list[Path] = []
    bar_dir = resolve_path(config, "bar_dir")
    files.extend(sorted(bar_dir.glob("year=*/data.parquet")))
    for key in ("dated_directory", "security_master", "splits", "dividends", "corporate_actions", "adj_factors", "coverage"):
        path = resolve_path(config, key)
        if path.exists():
            files.append(path)
        else:
            files.append(path)
    entries = []
    for path in files:
        if path.exists() and path.is_file():
            stat = path.stat()
            entries.append({
                "path": str(path.relative_to(Path(config.get("_repo_root", REPO_ROOT))) if path.is_relative_to(Path(config.get("_repo_root", REPO_ROOT))) else path),
                "resolved_path": str(path),
                "bytes": stat.st_size,
                "sha256": file_hash(path),
                "modified_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            })
        else:
            entries.append({"path": str(path), "resolved_path": str(path), "missing": True})
    sibling_inventory = {}
    for name, rel in config.get("paths", {}).get("sibling_projects", {}).items():
        p = (Path(config.get("_repo_root", REPO_ROOT)) / rel).resolve()
        sibling_inventory[name] = {
            "path": str(p),
            "exists": p.exists(),
            "files_sample": sorted(str(x.name) for x in p.glob("*"))[:20] if p.exists() else [],
        }
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "files": entries,
        "siblings": sibling_inventory,
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True, default=str) + "\n")
    tmp.replace(path)


def stage_fingerprint(stage: str, config: Mapping[str, Any], manifest_hash: str, extra: Any = None) -> str:
    return object_hash({
        "stage": stage,
        "config_hash": object_hash(public_config(config)),
        "manifest_hash": manifest_hash,
        "implementation_hash": implementation_hash(),
        "extra": extra,
    })


def append_attempt(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps({**payload, "logged_at": datetime.now(UTC).isoformat()}, sort_keys=True, default=str) + "\n")
