from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


LATEST_RUN_POINTER = Path("reports/live_runs/latest_run.json")


def utc_timestamp_slug(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    return current.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def utc_timestamp_iso(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    return current.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def sanitize_path_part(value: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", (value or "").strip())
    cleaned = cleaned.strip(".-")
    return cleaned or "run"


def live_runs_dir(repo_root: Path) -> Path:
    return repo_root / "reports" / "live_runs"


def latest_run_pointer_path(repo_root: Path) -> Path:
    return repo_root / LATEST_RUN_POINTER


def _git_output(repo_root: Path, *args: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = completed.stdout.strip()
    return value or None


def git_metadata(repo_root: Path) -> dict[str, object]:
    branch = _git_output(repo_root, "rev-parse", "--abbrev-ref", "HEAD")
    commit = _git_output(repo_root, "rev-parse", "HEAD")
    tag_at_head = _git_output(repo_root, "tag", "--points-at", "HEAD")
    dirty = bool(_git_output(repo_root, "status", "--short"))
    return {
        "branch": branch,
        "commit": commit,
        "tag_at_head": tag_at_head.splitlines() if tag_at_head else [],
        "dirty": dirty,
    }


def create_live_run_manifest(
    repo_root: Path,
    *,
    label: str | None = None,
    bridge_script: str | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    repo_root = repo_root.resolve()
    created_at = utc_timestamp_iso(now)
    git = git_metadata(repo_root)
    branch_slug = sanitize_path_part(str(git.get("branch") or "detached"))
    run_id_parts = [utc_timestamp_slug(now), branch_slug]
    if label:
        run_id_parts.append(sanitize_path_part(label))
    run_id = "_".join(run_id_parts)

    run_dir = live_runs_dir(repo_root) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    telemetry_path = run_dir / "telemetry.jsonl"
    summary_path = run_dir / "live_evaluation_summary.json"
    frames_output_path = run_dir / "live_evaluation_frames.jsonl"

    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "label": label,
        "created_at": created_at,
        "closed_at": None,
        "repo_root": str(repo_root),
        "bridge_script": bridge_script,
        "git": git,
        "paths": {
            "manifest": str(manifest_path),
            "telemetry": str(telemetry_path),
            "summary": str(summary_path),
            "frames_output": str(frames_output_path),
        },
        "stats": {
            "messages_received": 0,
            "records_written": 0,
        },
    }
    write_manifest(manifest_path, manifest)
    write_latest_run_pointer(repo_root, manifest_path, run_id, created_at)
    return manifest


def write_manifest(manifest_path: Path, manifest: dict[str, object]) -> None:
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def update_live_run_manifest(manifest_path: Path, **updates: object) -> dict[str, object]:
    manifest = load_live_run_manifest(manifest_path) or {}
    for key, value in updates.items():
        if key == "stats" and isinstance(value, dict):
            current_stats = manifest.get("stats")
            if not isinstance(current_stats, dict):
                current_stats = {}
            current_stats.update(value)
            manifest["stats"] = current_stats
            continue
        manifest[key] = value
    write_manifest(manifest_path, manifest)
    return manifest


def write_latest_run_pointer(
    repo_root: Path,
    manifest_path: Path,
    run_id: str,
    created_at: str,
) -> None:
    pointer_path = latest_run_pointer_path(repo_root)
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_path.write_text(
        json.dumps({
            "run_id": run_id,
            "created_at": created_at,
            "manifest_path": str(manifest_path.resolve()),
        }, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_live_run_manifest(manifest_path: Path) -> dict[str, object] | None:
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def find_latest_live_run_manifest(repo_root: Path) -> dict[str, object] | None:
    pointer = load_live_run_manifest(latest_run_pointer_path(repo_root))
    if pointer is not None:
        manifest_value = pointer.get("manifest_path")
        if isinstance(manifest_value, str):
            manifest = load_live_run_manifest(Path(manifest_value))
            if manifest is not None:
                return manifest

    manifests = sorted(
        live_runs_dir(repo_root).glob("*/manifest.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for manifest_path in manifests:
        manifest = load_live_run_manifest(manifest_path)
        if manifest is not None:
            return manifest
    return None
