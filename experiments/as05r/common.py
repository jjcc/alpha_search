"""Configuration, hashing, manifest and stage helpers for AS05R."""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import platform
import subprocess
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
    return {k: v for k, v in config.items() if not str(k).startswith("_")}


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
    return sorted(PACKAGE_DIR.glob("*.py"))


def implementation_hash() -> str:
    digest = hashlib.sha256()
    for path in implementation_files():
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def resolve_path(config: Mapping[str, Any], key: str | Path) -> Path:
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
    out: dict[str, Any] = {"head": None, "branch": None, "status": None, "dirty_diff_sha256": None, "dirty": None}
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain=v1"], cwd=repo, capture_output=True, text=True, check=True).stdout
        diff = subprocess.run(["git", "diff", "--binary"], cwd=repo, capture_output=True, check=True).stdout
        out.update(head=head, branch=branch, status=status, dirty=bool(status.strip()), dirty_diff_sha256=hashlib.sha256(diff).hexdigest())
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def dependency_versions() -> dict[str, str]:
    versions = {"python": platform.python_version(), "platform": platform.platform()}
    for name in ("numpy", "polars", "pyarrow", "scipy", "pytest"):
        try:
            mod = __import__(name)
            versions[name] = str(getattr(mod, "__version__", "unknown"))
        except Exception:
            versions[name] = "missing"
    return versions


def source_manifest(config: Mapping[str, Any]) -> dict[str, Any]:
    files: list[Path] = []
    bar_dir = resolve_path(config, "bar_dir")
    files.extend(sorted(bar_dir.glob("year=*/data.parquet")))
    for key in ("dated_directory", "security_master", "splits", "dividends", "corporate_actions", "adj_factors", "coverage"):
        files.append(resolve_path(config, key))
    as05_run_dir = resolve_path(config, "as05_run_dir")
    as05_files = []
    if as05_run_dir.exists():
        for p in sorted(as05_run_dir.rglob("*")):
            if p.is_file():
                as05_files.append(p)
    entries = []
    for path in files:
        if path.exists() and path.is_file():
            stat = path.stat()
            entries.append({
                "path": str(path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path),
                "resolved_path": str(path), "bytes": stat.st_size, "sha256": file_hash(path),
                "modified_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            })
        else:
            entries.append({"path": str(path), "resolved_path": str(path), "missing": True})
    as05_entries = []
    for path in as05_files:
        stat = path.stat()
        as05_entries.append({
            "path": str(path), "bytes": stat.st_size, "sha256": file_hash(path),
        })
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "files": entries,
        "as05_run_dir": {"path": str(as05_run_dir), "exists": as05_run_dir.exists(), "files": as05_entries},
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True, default=str) + "\n")
    tmp.replace(path)


def stage_fingerprint(stage: str, config: Mapping[str, Any], manifest_hash: str, extra: Any = None) -> str:
    return object_hash({
        "stage": stage, "config_hash": object_hash(public_config(config)),
        "manifest_hash": manifest_hash, "implementation_hash": implementation_hash(),
        "extra": extra,
    })


def append_attempt(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps({**payload, "logged_at": datetime.now(UTC).isoformat()}, sort_keys=True, default=str) + "\n")
