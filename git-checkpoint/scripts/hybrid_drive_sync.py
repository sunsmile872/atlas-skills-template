#!/usr/bin/env python3
"""
hybrid_drive_sync.py — Hybrid Git + Google Drive Checkpoint Engine

Manages 2-zone Google Drive backup & Time Capsule restore linked to Git commits:
  - latest/<rel_path>           : Human-browsable mirror updated in-place via `gdrive mutate update`
  - _snapshots/<sha12>__<name>  : Immutable content-addressed blobs for exact CLI rollback/restore

Zero external Python dependencies (Python 3.9+ stdlib only). Uses the `gdrive` CLI.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple


CONFIG_FILENAME = ".hybridsync"
MANIFEST_FILENAME = ".hybrid-manifest.json"
STASH_DIRNAME = ".hybrid-rollback-stash"
CHECKPOINT_SAVE_INTERVAL = 10


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


TRANSIENT_ERR_MARKERS = (
    "RATE_LIMIT_EXCEEDED",
    "rateLimitExceeded",
    "userRateLimitExceeded",
    "Error 429",
    "Error 500",
    "Error 502",
    "Error 503",
    "Error 504",
    "backendError",
)


def run_gdrive(args: List[str], check: bool = True, max_retries: int = 4) -> subprocess.CompletedProcess:
    cmd = ["gdrive"] + args
    proc = None
    for attempt in range(max_retries + 1):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0:
            return proc
        err = (proc.stderr or proc.stdout).strip()
        is_transient = any(marker in err for marker in TRANSIENT_ERR_MARKERS)
        if is_transient and attempt < max_retries:
            wait_s = (2 ** (attempt + 1)) + random.uniform(0.2, 1.2)
            print(f"   ⏳ Drive API rate-limited — retrying in {wait_s:.1f}s (attempt {attempt + 1}/{max_retries})...")
            time.sleep(wait_s)
            continue
        break
    assert proc is not None
    if check and proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"gdrive command failed ({' '.join(cmd)}): {err}")
    return proc


def check_gdrive_ready() -> Tuple[bool, str]:
    if shutil.which("gdrive") is None:
        return False, "gdrive CLI not found in PATH. Enable/install the Antigravity gdrive plugin first."
    proc = run_gdrive(["readonly", "quota"], check=False, max_retries=3)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        return False, f"gdrive is not authenticated or unreachable: {err}"
    return True, proc.stdout.strip().replace("\n", " | ")


def parse_json_output(raw: str):
    text = raw.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Some CLI builds print log lines before JSON; scan from first '[' or '{'
        for idx, ch in enumerate(text):
            if ch in "[{":
                try:
                    return json.loads(text[idx:])
                except json.JSONDecodeError:
                    continue
        raise RuntimeError(f"Failed to parse gdrive JSON output: {text[:300]}")


def extract_file_id_from_output(raw: str) -> str:
    text = raw.strip()
    if text:
        try:
            payload = parse_json_output(text)
            if isinstance(payload, dict):
                if "id" in payload and isinstance(payload["id"], str):
                    return payload["id"]
                if "file" in payload and isinstance(payload["file"], dict) and "id" in payload["file"]:
                    return payload["file"]["id"]
        except RuntimeError:
            pass
        # Fallback for gdrive CLI text output, e.g. "Created folder: Name (ID: 1abc...)" or "ID: 1abc..."
        m = re.search(r"\bID:\s*([A-Za-z0-9_-]{10,})\b", text)
        if m:
            return m.group(1)
    raise RuntimeError(f"Could not extract Drive file ID from gdrive output: {text[:300]}")


def find_item(name: str, parent_id: str, item_type: Optional[str] = None) -> Optional[dict]:
    args = ["readonly", "search", "--name-exact", name, "--parent-id", parent_id, "--json"]
    if item_type:
        args.extend(["--type", item_type])
    proc = run_gdrive(args)
    items = parse_json_output(proc.stdout)
    if isinstance(items, list) and items:
        return items[0]
    return None


def ensure_folder(name: str, parent_id: str, cache: Dict[Tuple[str, str], str]) -> str:
    key = (parent_id, name)
    if key in cache:
        return cache[key]
    existing = find_item(name, parent_id, item_type="folder")
    if existing and existing.get("id"):
        cache[key] = existing["id"]
        return existing["id"]
    args = ["mutate", "mkdir", name, "--json"]
    if parent_id and parent_id != "root":
        args.extend(["--parent", parent_id])
    proc = run_gdrive(args)
    folder_id = extract_file_id_from_output(proc.stdout)
    cache[key] = folder_id
    return folder_id


def ensure_nested_folder(rel_dir: str, base_folder_id: str, cache: Dict[Tuple[str, str], str]) -> str:
    if not rel_dir or rel_dir == ".":
        return base_folder_id
    current_id = base_folder_id
    for part in Path(rel_dir).parts:
        if part in ("", "."):
            continue
        current_id = ensure_folder(part, current_id, cache)
    return current_id


def upload_new_file(local_path: Path, parent_id: str, upload_name: Optional[str] = None) -> str:
    temp_copy: Optional[Path] = None
    target_path = local_path
    try:
        if upload_name and upload_name != local_path.name:
            import tempfile
            tmp_dir = Path(tempfile.mkdtemp(prefix="hybrid_sync_"))
            temp_copy = tmp_dir / upload_name
            shutil.copy2(local_path, temp_copy)
            target_path = temp_copy
        proc = run_gdrive(["mutate", "upload", str(target_path), "--parent", parent_id, "--json"])
        return extract_file_id_from_output(proc.stdout)
    finally:
        if temp_copy and temp_copy.parent.exists():
            shutil.rmtree(temp_copy.parent, ignore_errors=True)


def update_existing_file(file_id: str, local_path: Path) -> bool:
    proc = run_gdrive(["mutate", "update", file_id, str(local_path), "--json"], check=False)
    return proc.returncode == 0


def trash_file(file_id: str) -> None:
    run_gdrive(["mutate", "trash", file_id], check=False)


def download_file(file_id: str, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest_path.parent / f".{dest_path.name}.hybrid_tmp"
    if tmp_dest.exists():
        tmp_dest.unlink()
    try:
        run_gdrive(["readonly", "download", file_id, "--out", str(tmp_dest)])
        tmp_dest.replace(dest_path)
    except Exception:
        if tmp_dest.exists():
            tmp_dest.unlink()
        raise


def load_config(repo_root: Path) -> dict:
    cfg_path = repo_root / CONFIG_FILENAME
    if not cfg_path.exists():
        raise FileNotFoundError(f"Missing {CONFIG_FILENAME} in {repo_root}")
    with cfg_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_config(repo_root: Path, cfg: dict) -> None:
    cfg_path = repo_root / CONFIG_FILENAME
    with cfg_path.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")


def load_manifest(repo_root: Path) -> dict:
    m_path = repo_root / MANIFEST_FILENAME
    if not m_path.exists():
        return {"schema_version": 1, "files": {}}
    with m_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if "files" not in data or not isinstance(data["files"], dict):
        data["files"] = {}
    return data


def save_manifest(repo_root: Path, manifest: dict) -> None:
    m_path = repo_root / MANIFEST_FILENAME
    ordered = {
        "schema_version": 1,
        "project_folder_name": manifest.get("project_folder_name", repo_root.name),
        "drive_project_folder_id": manifest.get("drive_project_folder_id", ""),
        "drive_latest_folder_id": manifest.get("drive_latest_folder_id", ""),
        "drive_snapshots_folder_id": manifest.get("drive_snapshots_folder_id", ""),
        "updated_at": now_iso(),
        "files": {k: manifest["files"][k] for k in sorted(manifest["files"].keys())},
    }
    with m_path.open("w", encoding="utf-8") as f:
        json.dump(ordered, f, indent=2, ensure_ascii=False)
        f.write("\n")


def is_excluded(rel_path: Path, exclude_dirs: set, exclude_patterns: List[str]) -> bool:
    for part in rel_path.parts[:-1]:
        if part in exclude_dirs:
            return True
    name = rel_path.name
    rel_str = rel_path.as_posix()
    for pat in exclude_patterns:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel_str, pat):
            return True
    return False


def scan_eligible_files(repo_root: Path, cfg: dict) -> Tuple[Dict[str, Path], List[Tuple[str, float]]]:
    """Return (rel_posix -> Path, skipped_oversized[(rel_posix, size_mb)])."""
    exclude_dirs = set(cfg.get("exclude_dirs", []))
    exclude_dirs.add(STASH_DIRNAME)
    exclude_patterns = cfg.get("exclude_patterns", [])
    max_file_mb = float(cfg.get("max_file_mb", 500))
    max_bytes = int(max_file_mb * 1024 * 1024)

    found: Dict[str, Path] = {}
    oversized: List[Tuple[str, float]] = []

    for rule in cfg.get("rules", []):
        base_rel = rule.get("base", ".")
        exts = {e.lower() for e in rule.get("extensions", [])}
        base_dir = repo_root / base_rel
        if not base_dir.exists() or not base_dir.is_dir():
            continue

        for root, dirs, files in os.walk(base_dir):
            # Prune excluded directories in-place for speed
            dirs[:] = sorted(d for d in dirs if d not in exclude_dirs and not d.startswith(".git"))
            root_path = Path(root)
            for fname in sorted(files):
                fpath = root_path / fname
                if not fpath.is_file() or fpath.is_symlink():
                    continue
                if fpath.suffix.lower() not in exts:
                    continue
                rel = fpath.relative_to(repo_root)
                if is_excluded(rel, exclude_dirs, exclude_patterns):
                    continue
                size = fpath.stat().st_size
                rel_posix = rel.as_posix()
                if size > max_bytes:
                    oversized.append((rel_posix, size / (1024 * 1024)))
                    continue
                found[rel_posix] = fpath

    return found, oversized


def ensure_drive_layout(repo_root: Path, cfg: dict) -> Tuple[str, str, str]:
    project_id = cfg.get("drive_project_folder_id", "").strip()
    latest_id = cfg.get("drive_latest_folder_id", "").strip()
    snapshots_id = cfg.get("drive_snapshots_folder_id", "").strip()

    if project_id and latest_id and snapshots_id:
        return project_id, latest_id, snapshots_id

    cache: Dict[Tuple[str, str], str] = {}
    root_name = cfg.get("drive_root_name", "Antigravity_Checkpoints")
    project_name = cfg.get("project_folder_name") or repo_root.name

    print(f"☁️  Initializing Google Drive folder layout: {root_name}/{project_name}/")
    root_folder_id = ensure_folder(root_name, "root", cache)
    project_id = ensure_folder(project_name, root_folder_id, cache)
    latest_id = ensure_folder("latest", project_id, cache)
    snapshots_id = ensure_folder("_snapshots", project_id, cache)

    cfg["drive_project_folder_id"] = project_id
    cfg["drive_latest_folder_id"] = latest_id
    cfg["drive_snapshots_folder_id"] = snapshots_id
    save_config(repo_root, cfg)
    return project_id, latest_id, snapshots_id


def cmd_init_drive(repo_root: Path, project_name: Optional[str] = None) -> int:
    ok, msg = check_gdrive_ready()
    if not ok:
        print(f"⚠️  {msg}")
        return 2

    cfg = load_config(repo_root)
    if project_name:
        cfg["project_folder_name"] = project_name
        # Reset IDs if switching project name intentionally when IDs are blank
    project_id, latest_id, snapshots_id = ensure_drive_layout(repo_root, cfg)

    manifest = load_manifest(repo_root)
    manifest["project_folder_name"] = cfg.get("project_folder_name", repo_root.name)
    manifest["drive_project_folder_id"] = project_id
    manifest["drive_latest_folder_id"] = latest_id
    manifest["drive_snapshots_folder_id"] = snapshots_id
    save_manifest(repo_root, manifest)

    print(f"✅ Google Drive connected ({msg})")
    print(f"   • Project Folder:  https://drive.google.com/drive/folders/{project_id}")
    print(f"   • Latest Mirror:   https://drive.google.com/drive/folders/{latest_id}")
    print(f"   • Time Snapshots:  https://drive.google.com/drive/folders/{snapshots_id}")
    return 0


def cmd_status(repo_root: Path) -> int:
    cfg = load_config(repo_root)
    if not cfg.get("enabled", True):
        print("ℹ️  Hybrid Drive sync is disabled in .hybridsync")
        return 0

    manifest = load_manifest(repo_root)
    tracked = manifest.get("files", {})
    local_files, oversized = scan_eligible_files(repo_root, cfg)

    new_files = []
    modified_files = []
    unchanged_files = []
    deleted_files = []

    for rel, fpath in sorted(local_files.items()):
        entry = tracked.get(rel)
        if not entry:
            new_files.append(rel)
        else:
            digest = sha256_file(fpath)
            if digest != entry.get("sha256") or not entry.get("snapshot_file_id"):
                modified_files.append(rel)
            else:
                unchanged_files.append(rel)

    for rel in sorted(tracked.keys()):
        if rel not in local_files:
            deleted_files.append(rel)

    total_mb = sum(p.stat().st_size for p in local_files.values()) / (1024 * 1024)
    print("☁️  Hybrid Drive Sync Status")
    print(f"   • Drive Folder:    {cfg.get('drive_root_name', 'Antigravity_Checkpoints')}/{cfg.get('project_folder_name', repo_root.name)}")
    if cfg.get("drive_project_folder_id"):
        print(f"   • Drive URL:       https://drive.google.com/drive/folders/{cfg['drive_project_folder_id']}")
    else:
        print("   • Drive URL:       (not initialized yet — run init-drive or save)")
    print(f"   • Eligible Local:  {len(local_files)} files ({total_mb:.2f} MB)")
    print(f"   • Tracked in Git:  {len(tracked)} files")
    print(f"   • Pending Upload:  {len(new_files)} new, {len(modified_files)} modified, {len(deleted_files)} removed, {len(unchanged_files)} unchanged")
    if oversized:
        print(f"   • ⚠️  Skipped (> {cfg.get('max_file_mb', 500)} MB): {len(oversized)} file(s)")
        for rel, sz in oversized[:5]:
            print(f"      - {rel} ({sz:.1f} MB)")
    return 0


def cmd_sync(repo_root: Path, dry_run: bool = False) -> int:
    cfg = load_config(repo_root)
    if not cfg.get("enabled", True):
        print("ℹ️  Hybrid Drive sync is disabled in .hybridsync — skipping.")
        return 0

    local_files, oversized = scan_eligible_files(repo_root, cfg)
    manifest = load_manifest(repo_root)
    tracked = manifest.get("files", {})

    # Compute diff locally first
    to_upload: List[Tuple[str, Path, str, int]] = []
    to_update: List[Tuple[str, Path, str, int, dict]] = []
    unchanged_count = 0
    to_remove: List[Tuple[str, dict]] = []

    # Build content-hash -> snapshot_file_id map from existing manifest to avoid duplicate snapshot uploads
    known_snapshots: Dict[str, Tuple[str, str]] = {}
    for entry in tracked.values():
        if entry.get("sha256") and entry.get("snapshot_file_id"):
            known_snapshots[entry["sha256"]] = (entry["snapshot_file_id"], entry.get("snapshot_name", ""))

    for rel, fpath in sorted(local_files.items()):
        digest = sha256_file(fpath)
        size = fpath.stat().st_size
        entry = tracked.get(rel)
        if not entry:
            to_upload.append((rel, fpath, digest, size))
        elif entry.get("sha256") != digest or not entry.get("snapshot_file_id") or not entry.get("latest_file_id"):
            to_update.append((rel, fpath, digest, size, entry))
        else:
            unchanged_count += 1

    for rel, entry in sorted(tracked.items()):
        if rel not in local_files:
            to_remove.append((rel, entry))

    if oversized:
        print(f"⚠️  Skipping {len(oversized)} oversized file(s) (> {cfg.get('max_file_mb', 500)} MB):")
        for rel, sz in oversized:
            print(f"   • {rel} ({sz:.1f} MB)")

    if not to_upload and not to_update and not to_remove:
        print(f"☁️  Google Drive up-to-date ({unchanged_count} large files unchanged, 0 bytes uploaded).")
        return 0

    upload_mb = (sum(x[3] for x in to_upload) + sum(x[3] for x in to_update)) / (1024 * 1024)
    print(
        f"☁️  Hybrid Drive Sync plan: {len(to_upload)} new, {len(to_update)} updated, "
        f"{len(to_remove)} removed, {unchanged_count} unchanged ({upload_mb:.2f} MB to transfer)"
    )

    if dry_run:
        for rel, _, _, sz in to_upload[:20]:
            print(f"   [NEW]    {rel} ({sz / 1048576:.2f} MB)")
        if len(to_upload) > 20:
            print(f"   ... and {len(to_upload) - 20} more new files")
        for rel, _, _, sz, _ in to_update[:20]:
            print(f"   [UPDATE] {rel} ({sz / 1048576:.2f} MB)")
        for rel, _ in to_remove[:20]:
            print(f"   [REMOVE] {rel}")
        print("ℹ️  Dry run complete — no changes made.")
        return 0

    ok, msg = check_gdrive_ready()
    if not ok:
        print(f"❌ {msg}")
        return 2

    project_id, latest_id, snapshots_id = ensure_drive_layout(repo_root, cfg)
    manifest["project_folder_name"] = cfg.get("project_folder_name", repo_root.name)
    manifest["drive_project_folder_id"] = project_id
    manifest["drive_latest_folder_id"] = latest_id
    manifest["drive_snapshots_folder_id"] = snapshots_id

    folder_cache: Dict[Tuple[str, str], str] = {}
    processed = 0
    total_ops = len(to_upload) + len(to_update)

    def get_or_upload_snapshot(fpath: Path, digest: str) -> Tuple[str, str]:
        if digest in known_snapshots:
            return known_snapshots[digest]
        snap_name = f"{digest[:12]}__{fpath.name}"
        existing = find_item(snap_name, snapshots_id)
        if existing and existing.get("id"):
            known_snapshots[digest] = (existing["id"], snap_name)
            return existing["id"], snap_name
        snap_id = upload_new_file(fpath, snapshots_id, upload_name=snap_name)
        known_snapshots[digest] = (snap_id, snap_name)
        return snap_id, snap_name

    # Process new files
    for rel, fpath, digest, size in to_upload:
        processed += 1
        rel_dir = Path(rel).parent.as_posix()
        print(f"   [{processed}/{total_ops}] ⬆️  NEW    {rel} ({size / 1048576:.2f} MB)")
        parent_folder_id = ensure_nested_folder(rel_dir, latest_id, folder_cache)
        existing_latest = find_item(fpath.name, parent_folder_id)
        if existing_latest and existing_latest.get("id"):
            latest_file_id = existing_latest["id"]
            if not update_existing_file(latest_file_id, fpath):
                latest_file_id = upload_new_file(fpath, parent_folder_id)
        else:
            latest_file_id = upload_new_file(fpath, parent_folder_id)

        snap_id, snap_name = get_or_upload_snapshot(fpath, digest)
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        tracked[rel] = {
            "sha256": digest,
            "size": size,
            "mtime": mtime_iso,
            "latest_file_id": latest_file_id,
            "snapshot_file_id": snap_id,
            "snapshot_name": snap_name,
        }
        if processed % CHECKPOINT_SAVE_INTERVAL == 0:
            save_manifest(repo_root, manifest)

    # Process modified files
    for rel, fpath, digest, size, old_entry in to_update:
        processed += 1
        rel_dir = Path(rel).parent.as_posix()
        print(f"   [{processed}/{total_ops}] 🔄 UPDATE {rel} ({size / 1048576:.2f} MB)")
        latest_file_id = old_entry.get("latest_file_id", "")
        updated_ok = False
        if latest_file_id:
            updated_ok = update_existing_file(latest_file_id, fpath)
        if not updated_ok:
            parent_folder_id = ensure_nested_folder(rel_dir, latest_id, folder_cache)
            existing_latest = find_item(fpath.name, parent_folder_id)
            if existing_latest and existing_latest.get("id") and update_existing_file(existing_latest["id"], fpath):
                latest_file_id = existing_latest["id"]
            else:
                latest_file_id = upload_new_file(fpath, parent_folder_id)

        snap_id, snap_name = get_or_upload_snapshot(fpath, digest)
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        tracked[rel] = {
            "sha256": digest,
            "size": size,
            "mtime": mtime_iso,
            "latest_file_id": latest_file_id,
            "snapshot_file_id": snap_id,
            "snapshot_name": snap_name,
        }
        if processed % CHECKPOINT_SAVE_INTERVAL == 0:
            save_manifest(repo_root, manifest)

    # Process removed local files (remove from latest mirror & manifest; keep _snapshots intact for Time Capsule!)
    for rel, old_entry in to_remove:
        print(f"   🗑️  REMOVE {rel} (kept in _snapshots for Time Capsule)")
        if old_entry.get("latest_file_id"):
            trash_file(old_entry["latest_file_id"])
        tracked.pop(rel, None)

    save_manifest(repo_root, manifest)
    print(
        f"✅ Google Drive sync complete! ({len(to_upload)} new, {len(to_update)} updated, "
        f"{len(to_remove)} removed, {unchanged_count} unchanged)"
    )
    print(f"   📂 Drive Folder: https://drive.google.com/drive/folders/{project_id}")
    return 0


def cmd_restore(repo_root: Path, git_ref: Optional[str] = None, stash_extra: bool = True) -> int:
    cfg = load_config(repo_root)
    if git_ref:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{git_ref}:{MANIFEST_FILENAME}"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print(f"ℹ️  No {MANIFEST_FILENAME} found in commit {git_ref} — skipping Drive restore.")
            return 0
        manifest = json.loads(proc.stdout)
    else:
        m_path = repo_root / MANIFEST_FILENAME
        if not m_path.exists():
            print(f"ℹ️  No {MANIFEST_FILENAME} found — nothing to restore from Google Drive.")
            return 0
        manifest = load_manifest(repo_root)

    target_files = manifest.get("files", {})
    ok, msg = check_gdrive_ready()
    if not ok:
        print(f"❌ {msg}")
        return 2

    restored = 0
    already_match = 0
    failed = 0

    for rel, meta in sorted(target_files.items()):
        dest = repo_root / rel
        expected_sha = meta.get("sha256", "")
        if dest.exists() and expected_sha and sha256_file(dest) == expected_sha:
            already_match += 1
            continue

        snap_id = meta.get("snapshot_file_id") or meta.get("latest_file_id")
        if not snap_id:
            print(f"   ⚠️  Missing Drive ID for {rel} — cannot restore.")
            failed += 1
            continue

        print(f"   ⬇️  RESTORE {rel}")
        try:
            download_file(snap_id, dest)
            actual_sha = sha256_file(dest)
            if expected_sha and actual_sha != expected_sha:
                print(f"   ⚠️  Checksum mismatch for {rel} (expected {expected_sha[:12]}, got {actual_sha[:12]})")
            restored += 1
        except Exception as e:
            print(f"   ❌ Failed to download {rel}: {e}")
            failed += 1

    # Safely stash extra local allowlisted files that didn't exist in target checkpoint
    stashed = 0
    if stash_extra:
        local_files, _ = scan_eligible_files(repo_root, cfg)
        extras = [rel for rel in sorted(local_files.keys()) if rel not in target_files]
        if extras:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            stash_base = repo_root / STASH_DIRNAME / stamp
            for rel in extras:
                src = repo_root / rel
                dst = stash_base / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                stashed += 1
            print(f"   📦 Stashed {stashed} newer local file(s) not in target checkpoint → {STASH_DIRNAME}/{stamp}/")

    print(
        f"✅ Drive Time Capsule restore complete: {restored} downloaded, "
        f"{already_match} already matched, {stashed} stashed, {failed} failed."
    )
    return 1 if failed > 0 else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Hybrid Git + Google Drive Checkpoint Engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-drive", help="Initialize Google Drive folders & write IDs to .hybridsync")
    p_init.add_argument("repo_root", nargs="?", default=".")
    p_init.add_argument("--project-name", default=None)

    p_sync = sub.add_parser("sync", help="Sync changed allowlisted files to Google Drive & update manifest")
    p_sync.add_argument("repo_root", nargs="?", default=".")
    p_sync.add_argument("--dry-run", action="store_true")

    p_restore = sub.add_parser("restore", help="Restore exact binary snapshots from Google Drive matching manifest")
    p_restore.add_argument("repo_root", nargs="?", default=".")
    p_restore.add_argument("--ref", default=None, help="Optional git commit ref to read .hybrid-manifest.json from")
    p_restore.add_argument("--no-stash", action="store_true", help="Do not stash newer local files absent from manifest")

    p_status = sub.add_parser("status", help="Show Hybrid Drive sync status")
    p_status.add_argument("repo_root", nargs="?", default=".")

    args = parser.parse_args()
    repo_root = Path(args.repo_root).resolve()

    if args.command == "init-drive":
        return cmd_init_drive(repo_root, project_name=args.project_name)
    if args.command == "sync":
        return cmd_sync(repo_root, dry_run=args.dry_run)
    if args.command == "restore":
        return cmd_restore(repo_root, git_ref=args.ref, stash_extra=not args.no_stash)
    if args.command == "status":
        return cmd_status(repo_root)
    return 1


if __name__ == "__main__":
    sys.exit(main())
